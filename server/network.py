"""WebSocket handler, message routing, chunk streaming, broadcast."""

import asyncio
import json
import uuid
import aiohttp
from aiohttp import web

from server.config import (
    CHUNK_WIDTH, CHUNK_DEPTH, VIEW_RADIUS, MAX_PLAYERS,
    BLOCK_AIR, BLOCK_WATER, BLOCK_DIAMOND, SHOOT_COOLDOWN,
    DAY_NIGHT_CYCLE, TEXTURES_ENABLED, BOT_NAME, MIC_ENABLED,
    PORTAL_MAX_DISTANCE,
    DIAMOND_HITS_REQUIRED, META_DIAMOND_DAMAGE_SHIFT, META_DIAMOND_DAMAGE_MASK,
)
from server.player import Player
from server.world import World

# Module-level state
players = {}  # id -> Player
world = None  # World instance, set by main.py
bot_companion = None  # BotCompanion instance, set by main.py
projectile_manager = None  # ProjectileManager instance, set by main.py
water_simulator = None  # WaterSimulator instance, set by main.py
creature_manager = None  # CreatureManager instance, set by main.py
portal_manager = None    # PortalManager instance, set by main.py
diamond_counts = {}  # player_id -> int (collected diamonds)
_last_shoot_time = {}  # player_id -> monotonic timestamp


async def websocket_handler(request):
    """Main WebSocket handler."""
    ws = web.WebSocketResponse()
    await ws.prepare(request)

    player_id = str(uuid.uuid4())[:8]
    player = None

    try:
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue

                if data.get("type") == "join" and player is None:
                    human_count = sum(1 for p in players.values()
                                     if not getattr(p, 'is_bot', False))
                    if human_count >= MAX_PLAYERS:
                        await ws.send_json({"type": "error", "message": "Server is full"})
                        break
                    name = str(data.get("name", "Player"))[:16]
                    player = Player(player_id, name, ws)
                    await handle_join(player)
                elif player is not None:
                    await handle_message(player, data)

            elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE):
                break
    except (ConnectionResetError, ConnectionAbortedError):
        pass
    finally:
        if player is not None:
            await handle_disconnect(player)

    return ws


async def handle_join(player):
    """Process player join."""
    # Find spawn position
    spawn_x, spawn_z = 8, 8
    spawn_y = world.find_spawn_y(spawn_x, spawn_z)
    player.x = float(spawn_x)
    player.y = float(spawn_y)
    player.z = float(spawn_z)

    # Add to players list
    players[player.id] = player

    # Send welcome (include hp info and feature flags)
    bot_kills = 0
    if bot_companion is not None:
        bot_kills = getattr(bot_companion, 'rabbit_kills', 0)
    diamond_counts.setdefault(player.id, 0)
    await send_to(player, {
        "type": "welcome",
        "id": player.id,
        "x": player.x,
        "y": player.y,
        "z": player.z,
        "hp": player.hp,
        "max_hp": player.max_hp,
        "day_night_cycle": DAY_NIGHT_CYCLE,
        "world_time": world.world_time,
        "textures_enabled": TEXTURES_ENABLED,
        "bot_kill_count": bot_kills,
        "diamond_count": diamond_counts[player.id],
        "bot_name": BOT_NAME,
        "mic_enabled": MIC_ENABLED,
    })

    # Send existing player list
    existing = [p.to_dict() for p in players.values() if p.id != player.id]
    if existing:
        await send_to(player, {"type": "player_list", "players": existing})

    # Send existing portals
    if portal_manager is not None:
        for portal in portal_manager.get_all_portals():
            await send_to(player, {
                "type": "portal_created",
                **portal.to_dict(),
            })

    # Broadcast new player to others
    await broadcast({
        "type": "player_joined",
        **player.to_dict(),
    }, exclude=player.id)

    # Send chunks around spawn
    await send_chunks_around_player(player)

    print(f"[+] {player.name} joined ({len(players)} players)")

    # Notify bot companion
    if bot_companion is not None:
        asyncio.create_task(bot_companion.on_player_join(player.name, player.id))


async def handle_disconnect(player):
    """Handle player disconnect."""
    players.pop(player.id, None)

    # Remove player portals
    if portal_manager is not None:
        removed = portal_manager.remove_player_portals(player.id)
        for pid in removed:
            await broadcast({
                "type": "portal_removed",
                "id": pid,
                "owner_id": player.id,
                "color": "",
            })

    await broadcast({
        "type": "player_left",
        "id": player.id,
        "name": player.name,
    })
    print(f"[-] {player.name} left ({len(players)} players)")

    # Notify bot companion
    if bot_companion is not None:
        asyncio.create_task(bot_companion.on_player_leave(player.name, player.id))


async def handle_message(player, data):
    """Route incoming message to appropriate handler."""
    msg_type = data.get("type")
    if msg_type == "player_move":
        await handle_move(player, data)
    elif msg_type == "block_break":
        await handle_block_break(player, data)
    elif msg_type == "block_place":
        await handle_block_place(player, data)
    elif msg_type == "chat":
        await handle_chat(player, data)
    elif msg_type == "shoot":
        await handle_shoot(player, data)
    elif msg_type == "portal_shoot":
        await handle_portal_shoot(player, data)
    elif msg_type == "mode_switch":
        await handle_mode_switch(player, data)


async def handle_move(player, data):
    """Update player position, broadcast to others, stream new chunks if needed."""
    old_chunk = player.get_chunk_pos()

    player.x = float(data.get("x", player.x))
    player.y = float(data.get("y", player.y))
    player.z = float(data.get("z", player.z))
    player.yaw = float(data.get("yaw", player.yaw))
    player.pitch = float(data.get("pitch", player.pitch))

    # Store velocity for portal teleportation
    player.vx = float(data.get("vx", 0))
    player.vy = float(data.get("vy", 0))
    player.vz = float(data.get("vz", 0))

    # Broadcast position to others
    await broadcast({
        "type": "player_moved",
        "id": player.id,
        "x": player.x,
        "y": player.y,
        "z": player.z,
        "yaw": player.yaw,
        "pitch": player.pitch,
    }, exclude=player.id)

    # Check if player moved to a new chunk
    new_chunk = player.get_chunk_pos()
    if new_chunk != old_chunk:
        await send_chunks_around_player(player)


async def handle_block_break(player, data):
    """Validate and process block break."""
    if player.mode == 'portal':
        return
    x = int(data.get("x", 0))
    y = int(data.get("y", 0))
    z = int(data.get("z", 0))

    current = world.get_block(x, y, z)
    if current == BLOCK_AIR or y == 0:  # can't break air or bedrock
        return

    # Diamond requires multiple hits
    if current == BLOCK_DIAMOND:
        meta = world.get_metadata(x, y, z)
        damage = ((meta & META_DIAMOND_DAMAGE_MASK) >> META_DIAMOND_DAMAGE_SHIFT) + 1
        if damage < DIAMOND_HITS_REQUIRED:
            # Store damage in metadata bits 5-7
            meta = (meta & ~META_DIAMOND_DAMAGE_MASK) | ((damage & 0x7) << META_DIAMOND_DAMAGE_SHIFT)
            world.set_metadata(x, y, z, meta)
            await broadcast({
                "type": "block_damage",
                "x": x, "y": y, "z": z,
                "damage": damage,
                "max_damage": DIAMOND_HITS_REQUIRED,
            })
            return
        # Diamond destroyed — award to player
        diamond_counts.setdefault(player.id, 0)
        diamond_counts[player.id] += 1
        await send_to(player, {
            "type": "diamond_collected",
            "count": diamond_counts[player.id],
        })

    world.set_block(x, y, z, BLOCK_AIR)
    world.set_metadata(x, y, z, 0)
    await broadcast({
        "type": "block_update",
        "x": x, "y": y, "z": z,
        "block_type": BLOCK_AIR,
        "water_level": 0,
    })

    # Trigger water recalculation around broken block
    if water_simulator:
        water_simulator.mark_dirty(x, y, z)


async def handle_block_place(player, data):
    """Validate and process block placement."""
    if player.mode == 'portal':
        return
    x = int(data.get("x", 0))
    y = int(data.get("y", 0))
    z = int(data.get("z", 0))
    block_type = int(data.get("block_type", 0))

    # Validate: can only place in air, block_type must be valid
    if block_type < 1 or block_type > 8:
        return
    current = world.get_block(x, y, z)
    if current != BLOCK_AIR and current != BLOCK_WATER:
        return

    if block_type == BLOCK_WATER:
        # Place water source
        world.set_water(x, y, z, 7, is_source=True)
        level = 7 | 0x08  # include source flag for client
    else:
        world.set_block(x, y, z, block_type)
        world.set_metadata(x, y, z, 0)
        level = 0

    await broadcast({
        "type": "block_update",
        "x": x, "y": y, "z": z,
        "block_type": block_type,
        "water_level": level,
    })

    # Trigger water flow from placed source or recalc if solid placed near water
    if water_simulator:
        water_simulator.mark_dirty(x, y, z)


def _raycast_target(player, max_dist=50.0):
    """Cast a ray from player eye in look direction, return (bx, bz) of first solid block or None."""
    import math
    eye_x = player.x
    eye_y = player.y + 1.6
    eye_z = player.z
    dx = -math.sin(player.yaw) * math.cos(player.pitch)
    dy = math.sin(player.pitch)
    dz = -math.cos(player.yaw) * math.cos(player.pitch)

    step = 0.5
    steps = int(max_dist / step)
    for i in range(1, steps):
        t = i * step
        rx = eye_x + dx * t
        ry = eye_y + dy * t
        rz = eye_z + dz * t
        bx = int(math.floor(rx))
        by = int(math.floor(ry))
        bz = int(math.floor(rz))
        block = world.get_block(bx, by, bz)
        if block != BLOCK_AIR and block != BLOCK_WATER:
            return (bx, bz)
    # If looking at sky, use a ground position far ahead
    far_x = int(math.floor(eye_x + dx * max_dist))
    far_z = int(math.floor(eye_z + dz * max_dist))
    return (far_x, far_z)


async def handle_chat(player, data):
    """Broadcast chat message. Supports commands: go:X:Y:Z, help."""
    message = str(data.get("message", ""))[:200]
    if not message:
        return

    msg_lower = message.strip().lower()

    # Command: help
    if msg_lower == "help":
        help_lines = [
            "=== Commandes ===",
            "go:X:Y:Z — Se teleporter (ex: go:100:64:200)",
            "help — Afficher cette aide",
            "=== Controles ===",
            "ZQSD/WASD — Se deplacer",
            "Espace — Sauter (x2 = double saut)",
            "F (maintenir) — Tir de boule de feu (charge)",
            "Alt — Mode vol",
            "Tab — Changer de mode (construction/portail)",
            "T — Ouvrir le chat",
        ]
        for line in help_lines:
            await send_to(player, {
                "type": "chat_message",
                "name": "[Systeme]",
                "message": line,
            })
        return

    # Command: go:X:Y:Z
    if msg_lower.startswith("go:"):
        parts = message.strip().split(":")
        if len(parts) == 4:
            try:
                tx = float(parts[1])
                ty = float(parts[2])
                tz = float(parts[3])
                player.x = tx
                player.y = ty
                player.z = tz
                # Notify all clients of the teleport
                await broadcast({
                    "type": "player_move",
                    "id": player.id,
                    "x": player.x,
                    "y": player.y,
                    "z": player.z,
                    "yaw": player.yaw,
                    "pitch": player.pitch,
                })
                # Confirm to the player
                await send_to(player, {
                    "type": "chat_message",
                    "name": "[Systeme]",
                    "message": f"Teleporte vers X={tx:.0f} Y={ty:.0f} Z={tz:.0f}",
                })
                # Send chunks around new position
                await send_chunks_around_player(player)
                # Tell client to update its own position
                await send_to(player, {
                    "type": "teleport",
                    "x": player.x,
                    "y": player.y,
                    "z": player.z,
                })
                return
            except (ValueError, IndexError):
                pass
        # Invalid format
        await send_to(player, {
            "type": "chat_message",
            "name": "[Systeme]",
            "message": "Format: go:X:Y:Z (ex: go:100:64:200)",
        })
        return

    await broadcast({
        "type": "chat_message",
        "name": player.name,
        "message": message,
    })
    print(f"[chat] {player.name}: {message}")

    # Notify bot companion with cursor target
    if bot_companion is not None:
        target = _raycast_target(player)
        asyncio.create_task(bot_companion.on_player_chat(player.name, message, target))


async def handle_shoot(player, data=None):
    """Handle player shoot request."""
    import time
    if getattr(player, 'is_dead', False):
        return

    charge = float(data.get("charge", 0)) if data else 0
    charge = max(0.0, min(1.0, charge))

    # Cooldown check
    now = time.monotonic()
    last = _last_shoot_time.get(player.id, 0)
    if now - last < SHOOT_COOLDOWN:
        return
    _last_shoot_time[player.id] = now

    if projectile_manager is not None:
        # Spawn from eye height
        eye_y = player.y + 1.6
        await projectile_manager.spawn(
            player.id,
            player.x, eye_y, player.z,
            player.yaw, player.pitch,
            charge,
        )


async def send_chunks_around_player(player):
    """Send/unload chunks based on player position — async generation, closest first."""
    cx, cz = player.get_chunk_pos()
    needed = set()
    for dx in range(-VIEW_RADIUS, VIEW_RADIUS + 1):
        for dz in range(-VIEW_RADIUS, VIEW_RADIUS + 1):
            needed.add((cx + dx, cz + dz))

    # Send new chunks — sorted by distance to player (closest first)
    to_send = needed - player.loaded_chunks
    to_send_sorted = sorted(to_send, key=lambda c: (c[0] - cx) ** 2 + (c[1] - cz) ** 2)

    # Generate chunks in parallel batches of 4
    batch_size = 4
    for i in range(0, len(to_send_sorted), batch_size):
        batch = to_send_sorted[i:i + batch_size]
        # Generate all chunks in batch concurrently
        chunks = await asyncio.gather(*(world.get_chunk_async(ccx, ccz) for ccx, ccz in batch))
        for chunk in chunks:
            await send_to(player, {
                "type": "chunk_data",
                **chunk.to_serializable(),
            })
            await asyncio.sleep(0)  # yield to event loop

    # Unload distant chunks
    to_unload = player.loaded_chunks - needed
    for (ccx, ccz) in to_unload:
        await send_to(player, {
            "type": "chunk_unload",
            "cx": ccx, "cz": ccz,
        })

    player.loaded_chunks = needed


async def handle_mode_switch(player, data):
    """Handle player mode switch (creation <-> portal)."""
    new_mode = str(data.get("mode", "creation"))
    if new_mode not in ("creation", "portal"):
        return
    player.mode = new_mode
    # Broadcast mode change (for UI indicators on other clients)
    await broadcast({
        "type": "player_mode",
        "id": player.id,
        "mode": new_mode,
    })


async def handle_portal_shoot(player, data):
    """Handle portal gun shot — raycast and place portal."""
    if portal_manager is None:
        return
    if getattr(player, 'is_dead', False):
        return
    if player.mode != 'portal':
        return

    color = str(data.get("color", "blue"))
    if color not in ("blue", "orange"):
        return

    # Server-side raycast to find hit surface
    result = _portal_raycast(player)
    if result is None:
        # Fizzle — no valid surface hit
        await send_to(player, {
            "type": "portal_fizzle",
            "color": color,
        })
        return

    hit_x, hit_y, hit_z, normal = result

    success, portal, error = await portal_manager.try_place_portal(
        player.id, color, hit_x, hit_y, hit_z,
        normal, player.yaw, player.pitch,
    )

    if not success:
        await send_to(player, {
            "type": "portal_fizzle",
            "color": color,
        })


def _portal_raycast(player):
    """
    Raycast from player eye to find first solid block surface.
    Returns (hit_x, hit_y, hit_z, normal_tuple) or None.
    """
    import math as m
    eye_x = player.x
    eye_y = player.y + 1.6
    eye_z = player.z
    dx = -m.sin(player.yaw) * m.cos(player.pitch)
    dy = m.sin(player.pitch)
    dz = -m.cos(player.yaw) * m.cos(player.pitch)

    # DDA-like stepping
    x = m.floor(eye_x)
    y = m.floor(eye_y)
    z = m.floor(eye_z)

    step_x = 1 if dx >= 0 else -1
    step_y = 1 if dy >= 0 else -1
    step_z = 1 if dz >= 0 else -1

    t_delta_x = abs(1 / dx) if dx != 0 else 1e30
    t_delta_y = abs(1 / dy) if dy != 0 else 1e30
    t_delta_z = abs(1 / dz) if dz != 0 else 1e30

    t_max_x = ((x + 1 - eye_x) if step_x > 0 else (eye_x - x)) * t_delta_x
    t_max_y = ((y + 1 - eye_y) if step_y > 0 else (eye_y - y)) * t_delta_y
    t_max_z = ((z + 1 - eye_z) if step_z > 0 else (eye_z - z)) * t_delta_z

    prev_x, prev_y, prev_z = x, y, z
    dist = 0
    max_dist = PORTAL_MAX_DISTANCE

    while dist < max_dist:
        block = world.get_block(x, y, z)
        if block != BLOCK_AIR and block != BLOCK_WATER:
            # Determine which face was hit from the previous step
            nx = prev_x - x
            ny = prev_y - y
            nz = prev_z - z
            # Normalize to unit (should already be 0 or +-1)
            if abs(nx) + abs(ny) + abs(nz) == 0:
                nx = 0
                ny = 1
                nz = 0
            return (x, y, z, (nx, ny, nz))

        prev_x, prev_y, prev_z = x, y, z

        if t_max_x < t_max_y:
            if t_max_x < t_max_z:
                dist = t_max_x
                t_max_x += t_delta_x
                x += step_x
            else:
                dist = t_max_z
                t_max_z += t_delta_z
                z += step_z
        else:
            if t_max_y < t_max_z:
                dist = t_max_y
                t_max_y += t_delta_y
                y += step_y
            else:
                dist = t_max_z
                t_max_z += t_delta_z
                z += step_z

    return None


async def broadcast(msg, exclude=None):
    """Send message to all connected players."""
    for pid, player in list(players.items()):
        if pid == exclude:
            continue
        if player.ws is None:  # skip bot (virtual player)
            continue
        try:
            await player.ws.send_json(msg)
        except Exception:
            pass


async def send_to(player, msg):
    """Send JSON message to a specific player."""
    if player.ws is None:  # skip bot
        return
    try:
        await player.ws.send_json(msg)
    except Exception:
        pass
