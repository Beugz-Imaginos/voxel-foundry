"""WebSocket handler, message routing, chunk streaming, broadcast."""

import asyncio
import hmac
import json
import math
import re
import struct
import time
import uuid
import zlib
import aiohttp
from aiohttp import web

from server.config import (
    CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT, VIEW_RADIUS, INITIAL_VIEW_RADIUS, MAX_PLAYERS,
    BLOCK_AIR, BLOCK_WATER, BLOCK_DIAMOND, BLOCK_RUNE_STONE,
    BLOCK_ARCANE_CRYSTAL, BLOCK_MOONSTONE, BLOCK_LUMINOUS_BRICK, SHOOT_COOLDOWN,
    DAY_NIGHT_CYCLE, TEXTURES_ENABLED, BOT_NAME, MIC_ENABLED,
    PORTAL_MAX_DISTANCE,
    DIAMOND_HITS_REQUIRED, META_DIAMOND_DAMAGE_SHIFT, META_DIAMOND_DAMAGE_MASK,
    FRIEND_ACCESS_CODE, PROTOCOL_VERSION, WORLD_COORD_LIMIT, PLACEABLE_BLOCK_IDS,
    SPAWN_X, SPAWN_Z,
    MAX_MOVES_PER_SECOND, MAX_BLOCK_OPS_PER_SECOND, MAX_CHAT_PER_10_SECONDS,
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
world_event_manager = None  # WorldEventManager instance, set by main.py
portal_manager = None    # PortalManager instance, set by main.py
storage = None           # WorldStorage instance, set by main.py
build_queue = None       # BuildQueue instance, set by main.py
diamond_counts = {}  # player_id -> int (collected diamonds)
_last_shoot_time = {}  # player_id -> monotonic timestamp

RELIC_BLOCKS = frozenset({
    BLOCK_RUNE_STONE, BLOCK_ARCANE_CRYSTAL, BLOCK_MOONSTONE, BLOCK_LUMINOUS_BRICK,
})

# A relic can answer differently as the shared sky changes. The windows are
# deliberately broad (roughly 30-60 seconds with the default day length), so
# they reward observation without forcing players to wait on a tiny timer.
SECRET_ECHOES = {
    0: {
        "id": "dawn_oath", "title": "Serment de l'Aube",
        "hint": "Revenez quand l'aube rougit l'horizon et examinez de nouveau le coeur du vestige.",
        "condition": "aube",
    },
    1: {
        "id": "root_voice", "title": "Voix des Racines",
        "hint": "La Brume des anciens ouvre la mémoire enfouie sous les racines.",
        "condition": "brume",
    },
    2: {
        "id": "zephyr_song", "title": "Chant du Zéphyr",
        "hint": "Au crépuscule, les pierres hautes répètent le chant du vent.",
        "condition": "crépuscule",
    },
    3: {
        "id": "storm_heart", "title": "Coeur de l'Orage",
        "hint": "La poussière arcanique de la nuit réveille la foudre froide des cimes.",
        "condition": "nuit arcanique",
    },
    4: {
        "id": "solar_eye", "title": "Oeil Solaire",
        "hint": "Lorsque le soleil domine les dunes, le disque enseveli peut enfin vous voir.",
        "condition": "haut soleil",
    },
}


def _secret_echo_status(biome, world_time):
    """Return the biome secret and whether its generous sky window is open."""
    secret = SECRET_ECHOES.get(int(biome))
    if secret is None:
        return None, False
    value = float(world_time) % 1.0
    ready = {
        0: 0.20 <= value < 0.34,
        1: 0.42 <= value < 0.60,
        2: 0.68 <= value < 0.82,
        3: 0.82 <= value < 1.0,
        4: 0.34 <= value < 0.60,
    }[int(biome)]
    return secret, ready


def _relic_cluster_strength(x, y, z, required=2):
    """Recognize a generated relic cluster without loading new chunks."""
    getter = getattr(world, "get_block_loaded", world.get_block)
    count = 0
    for dy in range(-4, 5):
        for dz in range(-4, 5):
            for dx in range(-4, 5):
                if dx * dx + dz * dz > 20:
                    continue
                if getter(x + dx, y + dy, z + dz) not in RELIC_BLOCKS:
                    continue
                count += 1
                if count >= required:
                    return count
    return count


def _unique_player_name(raw_name):
    name = re.sub(r"[^\w \-]", "", str(raw_name), flags=re.UNICODE)
    name = re.sub(r"\s+", " ", name).strip()[:16] or "Joueur"
    existing = {p.name.casefold() for p in players.values()}
    if name.casefold() not in existing:
        return name
    base = name[:12]
    suffix = 2
    while f"{base}#{suffix}".casefold() in existing:
        suffix += 1
    return f"{base}#{suffix}"[:16]


def _allow(player, key, limit, window_seconds):
    now = time.monotonic()
    bucket = player.rate_windows[key]
    while bucket and now - bucket[0] >= window_seconds:
        bucket.popleft()
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


def _finite_floats(data, keys, default=None):
    values = []
    for key in keys:
        raw = data.get(key, default)
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(value):
            return None
        values.append(value)
    return tuple(values)


def _clamp_view_radius(value, default=VIEW_RADIUS):
    """Return a safe per-player view radius accepted by the server."""
    try:
        radius = int(value)
    except (TypeError, ValueError, OverflowError):
        radius = int(default)
    return max(3, min(VIEW_RADIUS, radius))


def _validated_block_target(player, data):
    values = _finite_floats(data, ("x", "y", "z"))
    if values is None:
        return None
    x, y, z = (int(value) for value in values)
    if abs(x) > WORLD_COORD_LIMIT or abs(z) > WORLD_COORD_LIMIT:
        return None
    if y < 0 or y >= CHUNK_HEIGHT:
        return None
    eye_y = player.y + 1.6
    distance = math.sqrt(
        (x + 0.5 - player.x) ** 2
        + (y + 0.5 - eye_y) ** 2
        + (z + 0.5 - player.z) ** 2
    )
    return (x, y, z) if distance <= 6.75 else None


async def _position_correction(player):
    await send_to(player, {
        "type": "position_correction",
        "x": player.x, "y": player.y, "z": player.z,
        "yaw": player.yaw, "pitch": player.pitch,
    })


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
                    try:
                        client_protocol = int(data.get("protocol_version", 0) or 0)
                    except (TypeError, ValueError, OverflowError):
                        client_protocol = 0
                    if client_protocol != PROTOCOL_VERSION:
                        await ws.send_json({
                            "type": "error", "code": "client_outdated",
                            "message": "Client incompatible. Recharge la page.",
                        })
                        break
                    supplied_code = str(data.get("access_code", ""))
                    if FRIEND_ACCESS_CODE and not hmac.compare_digest(
                        supplied_code, FRIEND_ACCESS_CODE
                    ):
                        await ws.send_json({
                            "type": "error", "code": "invalid_access",
                            "message": "Code d'accès incorrect.",
                        })
                        break
                    human_count = sum(1 for p in players.values()
                                     if not getattr(p, 'is_bot', False))
                    if human_count >= MAX_PLAYERS:
                        await ws.send_json({"type": "error", "message": "Server is full"})
                        break
                    name = _unique_player_name(data.get("name", "Joueur"))
                    player = Player(player_id, name, ws)
                    player.view_radius = _clamp_view_radius(data.get("view_radius"))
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
    spawn_x, spawn_z = SPAWN_X, SPAWN_Z
    spawn_y = world.find_spawn_y(spawn_x, spawn_z)
    player.x = float(spawn_x)
    player.y = float(spawn_y)
    player.z = float(spawn_z)
    player.last_move_pos = (player.x, player.y, player.z)
    player.last_move_at = time.monotonic()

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
        "relic_fragment_count": player.relic_fragments,
        "secret_echo_count": player.secret_echoes,
        "world_echo_count": player.world_echoes,
        "bot_name": BOT_NAME,
        "mic_enabled": MIC_ENABLED,
        "protocol_version": PROTOCOL_VERSION,
        "view_radius": player.view_radius,
        "initial_view_radius": min(INITIAL_VIEW_RADIUS, player.view_radius),
    })

    # Send existing player list
    existing = [p.to_dict() for p in players.values() if p.id != player.id]
    if existing:
        await send_to(player, {"type": "player_list", "players": existing})

    if world_event_manager is not None:
        await world_event_manager.send_state_to(player)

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

    # Send only the playable spawn ring, then continue streaming in background.
    await send_chunks_around_player(
        player, min(INITIAL_VIEW_RADIUS, player.view_radius), phase="spawn"
    )
    player.streaming_task = asyncio.create_task(
        send_chunks_around_player(player, player.view_radius, phase="world")
    )

    print(f"[+] {player.name} joined ({len(players)} players)")

    # Notify bot companion
    if bot_companion is not None:
        asyncio.create_task(bot_companion.on_player_join(player.name, player.id))
    if build_queue is not None:
        await build_queue.send_state_to(player)


async def handle_disconnect(player):
    """Handle player disconnect."""
    players.pop(player.id, None)
    if player.streaming_task:
        player.streaming_task.cancel()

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
    elif msg_type == "creature_interact":
        await handle_creature_interact(player, data)
    elif msg_type == "relic_inspect":
        await handle_relic_inspect(player, data)
    elif msg_type == "relic_pulse":
        await handle_relic_pulse(player)
    elif msg_type == "view_radius":
        await handle_view_radius(player, data)
    elif msg_type == "bot_build_request" and build_queue is not None:
        await handle_bot_build_request(player, data)
    elif msg_type == "bot_preview_decision" and build_queue is not None:
        await build_queue.decide(
            player, data.get("job_id", ""), str(data.get("action", "")),
            str(data.get("prompt", "")),
        )
    elif msg_type == "bot_job_cancel" and build_queue is not None:
        await build_queue.cancel(player, data.get("job_id", ""))
    elif msg_type == "bot_undo_request" and build_queue is not None:
        await build_queue.undo(player, data.get("job_id") or None)


async def handle_creature_interact(player, data):
    """Validate a nearby creature interaction and return its reaction."""
    if creature_manager is None or not _allow(player, "creature_interact", 4, 2.0):
        return
    creature_id = str(data.get("id", ""))[:16]
    if not re.fullmatch(r"[0-9a-f]{1,16}", creature_id):
        return
    response = creature_manager.interact(player, creature_id)
    if response:
        await send_to(player, {"type": "creature_response", **response})


async def handle_relic_inspect(player, data):
    """Validate a nearby arcane block and reward the surrounding site once."""
    if not _allow(player, "relic_inspect", 4, 2.0):
        return
    coords = _validated_block_target(player, data)
    if coords is None:
        return
    x, y, z = coords
    block = world.get_block(x, y, z)
    if block not in RELIC_BLOCKS:
        return

    site = (math.floor(x / CHUNK_WIDTH), math.floor(z / CHUNK_DEPTH))
    awarded = site not in player.discovered_relic_sites
    if awarded:
        player.discovered_relic_sites.add(site)
        player.relic_fragments += 1
    biome = world.get_biome(x, z)
    secret, secret_ready = _secret_echo_status(biome, getattr(world, "world_time", 0.5))
    secret_id = secret["id"] if secret else None
    secret_unlocked = secret_id in player.awakened_secrets if secret_id else False
    secret_awakened = False
    cluster_strength = _relic_cluster_strength(x, y, z)
    if secret_id and secret_ready and not secret_unlocked and cluster_strength >= 2:
        player.awakened_secrets.add(secret_id)
        player.secret_echoes = len(player.awakened_secrets)
        player.max_hp = min(125, player.max_hp + 5)
        player.hp = player.max_hp
        secret_unlocked = True
        secret_awakened = True

    secret_reactions = {"guardians": 0, "passive": 0, "predators": 0}
    if secret_awakened and creature_manager is not None and hasattr(creature_manager, "awaken_secret"):
        secret_reactions = creature_manager.awaken_secret(player, biome, 34.0)

    secret_payload = None
    if secret:
        secret_payload = {
            "id": secret_id,
            "title": secret["title"],
            "hint": secret["hint"],
            "condition": secret["condition"],
            "ready": secret_ready,
            "eligible": cluster_strength >= 2,
            "awakened": secret_awakened,
            "unlocked": secret_unlocked,
            "count": player.secret_echoes,
            "total": len(SECRET_ECHOES),
            "reactions": secret_reactions,
        }

    await send_to(player, {
        "type": "relic_reward",
        "awarded": awarded,
        "count": player.relic_fragments,
        "biome": biome,
        "x": x, "y": y, "z": z,
        "hp": player.hp,
        "max_hp": player.max_hp,
        "secret": secret_payload,
    })
    if secret_awakened:
        await broadcast({
            "type": "secret_echo",
            "player_id": player.id,
            "x": x + 0.5,
            "y": y + 0.45,
            "z": z + 0.5,
            "biome": biome,
            "radius": 13.0,
            "title": secret["title"],
            "reactions": secret_reactions,
        })


RELIC_PULSE_COOLDOWN = 14.0
RELIC_PULSE_RADIUS = 28.0


async def handle_relic_pulse(player):
    """Cast a server-authoritative exploration pulse unlocked by the first relic."""
    if not _allow(player, "relic_pulse", 3, 2.0):
        return
    if player.relic_fragments < 1:
        await send_to(player, {
            "type": "relic_pulse_result",
            "accepted": False,
            "reason": "locked",
            "remaining": 0,
        })
        return

    now = time.monotonic()
    remaining = RELIC_PULSE_COOLDOWN - (now - player.last_relic_pulse_at)
    if remaining > 0:
        await send_to(player, {
            "type": "relic_pulse_result",
            "accepted": False,
            "reason": "cooldown",
            "remaining": round(remaining, 1),
        })
        return

    player.last_relic_pulse_at = now
    reactions = {"guardians": 0, "passive": 0, "predators": 0}
    if creature_manager is not None:
        reactions = creature_manager.resonate(player, RELIC_PULSE_RADIUS)
    event = {
        "type": "arcane_pulse",
        "player_id": player.id,
        "x": round(player.x, 2),
        "y": round(player.y + 0.35, 2),
        "z": round(player.z, 2),
        "biome": world.get_biome(player.x, player.z),
        "radius": RELIC_PULSE_RADIUS,
        "reactions": reactions,
    }
    await broadcast(event)
    world_event = None
    if world_event_manager is not None:
        world_event = await world_event_manager.resolve_near(player, 15.0)
    await send_to(player, {
        "type": "relic_pulse_result",
        "accepted": True,
        "cooldown": RELIC_PULSE_COOLDOWN,
        "reactions": reactions,
        "world_event": world_event,
    })


async def handle_move(player, data):
    """Update player position, broadcast to others, stream new chunks if needed."""
    if not _allow(player, "move", MAX_MOVES_PER_SECOND, 1.0):
        return
    values = _finite_floats(data, ("x", "y", "z", "yaw", "pitch"))
    if values is None:
        return
    x, y, z, yaw, pitch = values
    if max(abs(x), abs(z)) > WORLD_COORD_LIMIT or y < -32 or y > 256:
        await _position_correction(player)
        return
    now = time.monotonic()
    dt = max(0.01, now - player.last_move_at)
    px, py, pz = player.last_move_pos
    distance = math.sqrt((x - px) ** 2 + (y - py) ** 2 + (z - pz) ** 2)
    if distance > max(5.0, 40.0 * dt):
        await _position_correction(player)
        return

    old_chunk = player.get_chunk_pos()
    player.x, player.y, player.z = x, y, z
    player.yaw, player.pitch = yaw, max(-1.57, min(1.57, pitch))
    player.last_move_at = now
    player.last_move_pos = (x, y, z)

    # Store velocity for portal teleportation
    velocities = _finite_floats(data, ("vx", "vy", "vz"), default=0.0)
    if velocities is not None:
        player.vx, player.vy, player.vz = velocities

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
        if player.streaming_task and not player.streaming_task.done():
            player.streaming_task.cancel()
        player.streaming_task = asyncio.create_task(
            send_chunks_around_player(player, player.view_radius, phase="world")
        )


async def handle_view_radius(player, data):
    """Apply a bounded render distance without affecting other players."""
    if not _allow(player, "view_radius", 4, 10.0):
        return
    radius = _clamp_view_radius(data.get("radius"), player.view_radius)
    if radius != player.view_radius:
        player.view_radius = radius
        if player.streaming_task and not player.streaming_task.done():
            player.streaming_task.cancel()
        player.streaming_task = asyncio.create_task(
            send_chunks_around_player(player, radius, phase="world")
        )
    await send_to(player, {"type": "view_radius_changed", "radius": radius})


async def handle_block_break(player, data):
    """Validate and process block break."""
    if player.mode == 'portal':
        return
    coords = _validated_block_target(player, data)
    if coords is None or not _allow(player, "block", MAX_BLOCK_OPS_PER_SECOND, 1.0):
        return
    x, y, z = coords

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
    coords = _validated_block_target(player, data)
    if coords is None or not _allow(player, "block", MAX_BLOCK_OPS_PER_SECOND, 1.0):
        return
    x, y, z = coords
    try:
        block_type = int(data.get("block_type", 0))
    except (TypeError, ValueError, OverflowError):
        return

    # Validate: can only place in air, block_type must be valid
    if block_type not in PLACEABLE_BLOCK_IDS:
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
    if not _allow(player, "chat", MAX_CHAT_PER_10_SECONDS, 10.0):
        await send_to(player, {
            "type": "error", "code": "rate_limited",
            "message": "Tu envoies des messages trop rapidement.",
        })
        return

    msg_lower = message.strip().lower()

    if msg_lower.startswith("/build") and build_queue is not None:
        prompt = message.strip()[6:].strip()
        target_x, target_z = _raycast_target(player)
        target_y = world.find_build_y(target_x, target_z)
        await build_queue.request(player, prompt, (target_x, target_y, target_z))
        return

    if msg_lower == "/undo" and build_queue is not None:
        await build_queue.undo(player)
        return

    # Command: help
    if msg_lower == "help":
        help_lines = [
            "=== Commandes ===",
            "/build description - Preparer une construction avec apercu",
            "/undo - Annuler ta derniere construction du compagnon",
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
                if (not all(math.isfinite(v) for v in (tx, ty, tz))
                        or max(abs(tx), abs(tz)) > WORLD_COORD_LIMIT
                        or ty < -32 or ty > 256):
                    raise ValueError("coordinates outside world limits")
                player.x = tx
                player.y = ty
                player.z = tz
                player.last_move_pos = (tx, ty, tz)
                player.last_move_at = time.monotonic()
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
                if player.streaming_task and not player.streaming_task.done():
                    player.streaming_task.cancel()
                player.streaming_task = asyncio.create_task(
                    send_chunks_around_player(player, player.view_radius, phase="world")
                )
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


async def handle_bot_build_request(player, data):
    prompt = str(data.get("prompt", ""))
    target_x, target_z = _raycast_target(player)
    target_y = world.find_build_y(target_x, target_z)
    await build_queue.request(player, prompt, (target_x, target_y, target_z))


async def handle_shoot(player, data=None):
    """Handle player shoot request."""
    import time
    if getattr(player, 'is_dead', False):
        return

    try:
        charge = float(data.get("charge", 0)) if data else 0
    except (TypeError, ValueError, OverflowError):
        return
    if not math.isfinite(charge):
        return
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


async def send_chunks_around_player(player, radius=VIEW_RADIUS, phase="world"):
    """Send/unload chunks based on player position — async generation, closest first."""
    cx, cz = player.get_chunk_pos()
    needed = set()
    for dx in range(-radius, radius + 1):
        for dz in range(-radius, radius + 1):
            needed.add((cx + dx, cz + dz))

    # Send new chunks — sorted by distance to player (closest first)
    to_send = needed - player.loaded_chunks
    to_send_sorted = sorted(to_send, key=lambda c: (c[0] - cx) ** 2 + (c[1] - cz) ** 2)

    await send_to(player, {
        "type": "chunk_stream", "phase": phase,
        "loaded": 0, "total": len(to_send_sorted), "complete": not to_send_sorted,
    })

    # Generate chunks in parallel batches of 4
    batch_size = 4
    loaded = 0
    for i in range(0, len(to_send_sorted), batch_size):
        batch = to_send_sorted[i:i + batch_size]
        # Generate all chunks in batch concurrently
        chunks = await asyncio.gather(*(world.get_chunk_async(ccx, ccz) for ccx, ccz in batch))
        for chunk in chunks:
            await send_chunk_binary(player, chunk)
            player.loaded_chunks.add((chunk.cx, chunk.cz))
            loaded += 1
            await asyncio.sleep(0)  # yield to event loop
        await send_to(player, {
            "type": "chunk_stream", "phase": phase,
            "loaded": loaded, "total": len(to_send_sorted),
            "complete": loaded >= len(to_send_sorted),
        })

    # Unload distant chunks
    to_unload = player.loaded_chunks - needed
    for (ccx, ccz) in to_unload:
        await send_to(player, {
            "type": "chunk_unload",
            "cx": ccx, "cz": ccz,
        })

    player.loaded_chunks = needed


async def send_chunk_binary(player, chunk):
    """Send a VFC2 zlib-compressed blocks+metadata+biomes frame."""
    if player.ws is None:
        return
    raw = bytes(chunk.blocks) + bytes(chunk.metadata) + bytes(chunk.biomes)
    header = struct.pack("<4siiI", b"VFC2", chunk.cx, chunk.cz, zlib.crc32(raw))
    try:
        await player.ws.send_bytes(header + zlib.compress(raw, level=4))
    except (ConnectionResetError, RuntimeError):
        return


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
