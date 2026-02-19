"""Projectile system: server-side projectile simulation with block/player collision."""

import asyncio
import math
import uuid
import logging
from server.config import (
    PROJECTILE_SPEED, PROJECTILE_DAMAGE, PROJECTILE_LIFETIME,
    PROJECTILE_BLOCK_DAMAGE, BLOCK_AIR, BLOCK_WATER, BLOCK_DIAMOND,
    PLAYER_MAX_HP, PLAYER_RESPAWN_TIME, META_BLOOD,
    DIAMOND_HITS_REQUIRED, META_DIAMOND_DAMAGE_SHIFT, META_DIAMOND_DAMAGE_MASK,
)

logger = logging.getLogger("projectile")


class Projectile:
    """A single projectile in flight."""

    def __init__(self, owner_id, x, y, z, dx, dy, dz, charge=0):
        self.id = str(uuid.uuid4())[:8]
        self.owner_id = owner_id
        self.x = x
        self.y = y
        self.z = z
        self.dx = dx
        self.dy = dy
        self.dz = dz
        self.charge = charge
        self.speed = PROJECTILE_SPEED
        self.lifetime = PROJECTILE_LIFETIME + charge * 1.0
        self.alive = True

    def update(self, dt):
        """Advance the projectile position."""
        self.x += self.dx * self.speed * dt
        self.y += self.dy * self.speed * dt
        self.z += self.dz * self.speed * dt
        self.lifetime -= dt
        if self.lifetime <= 0:
            self.alive = False


class ProjectileManager:
    """Manages all active projectiles, checks collisions, broadcasts events."""

    def __init__(self, world, network_module):
        self.world = world
        self.network = network_module
        self.projectiles = []
        self._events = []  # collected during tick, broadcast after

    async def spawn(self, owner_id, x, y, z, yaw, pitch, charge=0):
        """Create a projectile from a player's position and look direction."""
        # Direction from yaw/pitch (same as Three.js camera convention)
        dx = -math.sin(yaw) * math.cos(pitch)
        dy = math.sin(pitch)
        dz = -math.cos(yaw) * math.cos(pitch)

        # Normalize
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        if length < 0.001:
            return
        dx /= length
        dy /= length
        dz /= length

        # Offset spawn slightly forward to avoid self-collision
        proj = Projectile(
            owner_id,
            x + dx * 0.8,
            y + dy * 0.8,
            z + dz * 0.8,
            dx, dy, dz,
            charge,
        )
        self.projectiles.append(proj)

        # Broadcast spawn to all clients
        await self.network.broadcast({
            "type": "projectile_spawn",
            "id": proj.id,
            "owner_id": owner_id,
            "x": proj.x,
            "y": proj.y,
            "z": proj.z,
            "dx": proj.dx,
            "dy": proj.dy,
            "dz": proj.dz,
            "speed": proj.speed,
            "charge": proj.charge,
        })

    async def tick(self, dt):
        """Update all projectiles with ray-stepped collision detection."""
        players = self.network.players

        for proj in self.projectiles:
            if not proj.alive:
                continue

            # Ray-step: check every ~0.5 block along the path to avoid tunneling
            move_dist = proj.speed * dt
            steps = max(1, int(math.ceil(move_dist * 2)))
            sx = proj.dx * proj.speed * dt / steps
            sy = proj.dy * proj.speed * dt / steps
            sz = proj.dz * proj.speed * dt / steps

            hit = False
            for _ in range(steps):
                proj.x += sx
                proj.y += sy
                proj.z += sz

                # Block collision (use non-blocking lookup to avoid chunk gen lag)
                bx = int(math.floor(proj.x))
                by = int(math.floor(proj.y))
                bz = int(math.floor(proj.z))
                block = self.world.get_block_loaded(bx, by, bz)

                if block != BLOCK_AIR and block != BLOCK_WATER:
                    proj.alive = False
                    hit = True

                    if PROJECTILE_BLOCK_DAMAGE and by > 0:
                        # Charged shots destroy blocks in a spherical radius
                        blast = 1 + int(proj.charge * 4)  # 1 normal, up to 5
                        destroyed = []
                        diamond_damaged = []
                        for bx2 in range(bx - blast, bx + blast + 1):
                            for by2 in range(max(1, by - blast), by + blast + 1):
                                for bz2 in range(bz - blast, bz + blast + 1):
                                    # Spherical check
                                    dx2 = bx2 - bx
                                    dy2 = by2 - by
                                    dz2 = bz2 - bz
                                    if dx2*dx2 + dy2*dy2 + dz2*dz2 > blast*blast:
                                        continue
                                    b = self.world.get_block(bx2, by2, bz2)
                                    if b != BLOCK_AIR and b != BLOCK_WATER:
                                        if b == BLOCK_DIAMOND:
                                            # Diamond: apply damage (charged=2, normal=1)
                                            hits = 2 if proj.charge > 0.3 else 1
                                            meta = self.world.get_metadata(bx2, by2, bz2)
                                            dmg = ((meta & META_DIAMOND_DAMAGE_MASK) >> META_DIAMOND_DAMAGE_SHIFT) + hits
                                            if dmg >= DIAMOND_HITS_REQUIRED:
                                                self.world.set_block(bx2, by2, bz2, BLOCK_AIR)
                                                self.world.set_metadata(bx2, by2, bz2, 0)
                                                destroyed.append({"x": bx2, "y": by2, "z": bz2})
                                                # Award diamond to shooter
                                                dc = self.network.diamond_counts
                                                dc.setdefault(proj.owner_id, 0)
                                                dc[proj.owner_id] = dc.get(proj.owner_id, 0) + 1
                                                owner = self.network.players.get(proj.owner_id)
                                                if owner and hasattr(owner, 'ws') and owner.ws:
                                                    await self.network.send_to(owner, {
                                                        "type": "diamond_collected",
                                                        "count": dc[proj.owner_id],
                                                    })
                                            else:
                                                meta = (meta & ~META_DIAMOND_DAMAGE_MASK) | ((dmg & 0x7) << META_DIAMOND_DAMAGE_SHIFT)
                                                self.world.set_metadata(bx2, by2, bz2, meta)
                                                diamond_damaged.append({"x": bx2, "y": by2, "z": bz2, "damage": dmg})
                                        else:
                                            self.world.set_block(bx2, by2, bz2, BLOCK_AIR)
                                            self.world.set_metadata(bx2, by2, bz2, 0)
                                            destroyed.append({"x": bx2, "y": by2, "z": bz2})
                        # Batch broadcast all destroyed blocks at once
                        if destroyed:
                            await self.network.broadcast({
                                "type": "block_updates_batch",
                                "updates": [{"x": d["x"], "y": d["y"], "z": d["z"],
                                              "block_type": BLOCK_AIR, "water_level": 0}
                                             for d in destroyed],
                            })
                            if self.network.water_simulator:
                                for d in destroyed:
                                    self.network.water_simulator.mark_dirty(d["x"], d["y"], d["z"])
                        # Broadcast diamond damage
                        for dd in diamond_damaged:
                            await self.network.broadcast({
                                "type": "block_damage",
                                "x": dd["x"], "y": dd["y"], "z": dd["z"],
                                "damage": dd["damage"],
                                "max_damage": DIAMOND_HITS_REQUIRED,
                            })

                    await self.network.broadcast({
                        "type": "projectile_hit",
                        "id": proj.id,
                        "x": proj.x, "y": proj.y, "z": proj.z,
                        "hit_type": "block",
                    })
                    break

                # Player collision (checked at each sub-step)
                for pid, player in list(players.items()):
                    if pid == proj.owner_id:
                        continue
                    if getattr(player, 'is_dead', False):
                        continue

                    dx = proj.x - player.x
                    dy = proj.y - (player.y + 0.9)
                    dz = proj.z - player.z
                    dist_sq = dx * dx + dy * dy + dz * dz

                    if dist_sq < 0.64:
                        proj.alive = False
                        hit = True

                        damage = int(PROJECTILE_DAMAGE * (1 + proj.charge * 2))
                        player.hp = max(0, player.hp - damage)

                        # Notify bot when hit by a projectile
                        if getattr(player, 'is_bot', False):
                            bot = getattr(self.network, 'bot_companion', None)
                            if bot:
                                shooter = players.get(proj.owner_id)
                                shooter_name = shooter.name if shooter else "???"
                                asyncio.create_task(bot.on_hit(shooter_name))

                        await self.network.broadcast({
                            "type": "projectile_hit",
                            "id": proj.id,
                            "x": proj.x, "y": proj.y, "z": proj.z,
                            "hit_type": "player",
                        })

                        await self.network.broadcast({
                            "type": "player_hp",
                            "id": pid,
                            "hp": player.hp,
                            "max_hp": player.max_hp,
                        })

                        if player.hp <= 0:
                            player.is_dead = True
                            player.respawn_timer = PLAYER_RESPAWN_TIME
                            shooter = players.get(proj.owner_id)
                            killer_name = shooter.name if shooter else "???"
                            await self.network.broadcast({
                                "type": "player_death",
                                "id": pid,
                                "name": player.name,
                                "killer": killer_name,
                            })
                            logger.info(f"{player.name} killed by {killer_name}")

                        break

                # Creature collision
                if not hit:
                    creature_mgr = getattr(self.network, 'creature_manager', None)
                    if creature_mgr:
                        # Area damage: kill ALL creatures in blast radius
                        blast = 1 + int(proj.charge * 4)
                        hit_creatures = creature_mgr.get_creatures_in_radius(
                            proj.x, proj.y, proj.z, float(blast) + 0.5
                        )
                        if hit_creatures:
                            proj.alive = False
                            hit = True
                            c_damage = int(PROJECTILE_DAMAGE * (1 + proj.charge * 2))
                            await self.network.broadcast({
                                "type": "projectile_hit",
                                "id": proj.id,
                                "x": proj.x, "y": proj.y, "z": proj.z,
                                "hit_type": "creature",
                            })
                            for creature in hit_creatures:
                                killed = creature_mgr.damage(creature.id, c_damage)
                                if killed:
                                    await self.network.broadcast({
                                        "type": "creature_death",
                                        "id": creature.id,
                                        "x": creature.x, "y": creature.y, "z": creature.z,
                                        "killer_id": proj.owner_id,
                                    })
                                    # Track bot rabbit kills
                                    from server.config import BOT_ID
                                    if proj.owner_id == BOT_ID and creature.type == "rabbit":
                                        bot = getattr(self.network, 'bot_companion', None)
                                        if bot:
                                            bot.rabbit_kills += 1
                                            await self.network.broadcast({
                                                "type": "bot_kill_count",
                                                "count": bot.rabbit_kills,
                                            })

                            # Destroy blocks in blast radius FIRST
                            if PROJECTILE_BLOCK_DAMAGE and blast > 0:
                                cx = int(math.floor(proj.x))
                                cy = int(math.floor(proj.y))
                                cz = int(math.floor(proj.z))
                                destroyed = []
                                diamond_damaged = []
                                for bx2 in range(cx - blast, cx + blast + 1):
                                    for by2 in range(max(1, cy - blast), cy + blast + 1):
                                        for bz2 in range(cz - blast, cz + blast + 1):
                                            dx2 = bx2 - cx
                                            dy2 = by2 - cy
                                            dz2 = bz2 - cz
                                            if dx2*dx2 + dy2*dy2 + dz2*dz2 > blast*blast:
                                                continue
                                            b = self.world.get_block(bx2, by2, bz2)
                                            if b != BLOCK_AIR and b != BLOCK_WATER:
                                                if b == BLOCK_DIAMOND:
                                                    hits = 2 if proj.charge > 0.3 else 1
                                                    meta = self.world.get_metadata(bx2, by2, bz2)
                                                    dmg = ((meta & META_DIAMOND_DAMAGE_MASK) >> META_DIAMOND_DAMAGE_SHIFT) + hits
                                                    if dmg >= DIAMOND_HITS_REQUIRED:
                                                        self.world.set_block(bx2, by2, bz2, BLOCK_AIR)
                                                        self.world.set_metadata(bx2, by2, bz2, 0)
                                                        destroyed.append({"x": bx2, "y": by2, "z": bz2})
                                                        dc = self.network.diamond_counts
                                                        dc.setdefault(proj.owner_id, 0)
                                                        dc[proj.owner_id] = dc.get(proj.owner_id, 0) + 1
                                                        owner = self.network.players.get(proj.owner_id)
                                                        if owner and hasattr(owner, 'ws') and owner.ws:
                                                            await self.network.send_to(owner, {
                                                                "type": "diamond_collected",
                                                                "count": dc[proj.owner_id],
                                                            })
                                                    else:
                                                        meta = (meta & ~META_DIAMOND_DAMAGE_MASK) | ((dmg & 0x7) << META_DIAMOND_DAMAGE_SHIFT)
                                                        self.world.set_metadata(bx2, by2, bz2, meta)
                                                        diamond_damaged.append({"x": bx2, "y": by2, "z": bz2, "damage": dmg})
                                                else:
                                                    self.world.set_block(bx2, by2, bz2, BLOCK_AIR)
                                                    self.world.set_metadata(bx2, by2, bz2, 0)
                                                    destroyed.append({"x": bx2, "y": by2, "z": bz2})
                                if destroyed:
                                    await self.network.broadcast({
                                        "type": "block_updates_batch",
                                        "updates": [{"x": d["x"], "y": d["y"], "z": d["z"],
                                                      "block_type": BLOCK_AIR, "water_level": 0}
                                                     for d in destroyed],
                                    })
                                    if self.network.water_simulator:
                                        for d in destroyed:
                                            self.network.water_simulator.mark_dirty(d["x"], d["y"], d["z"])
                                for dd in diamond_damaged:
                                    await self.network.broadcast({
                                        "type": "block_damage",
                                        "x": dd["x"], "y": dd["y"], "z": dd["z"],
                                        "damage": dd["damage"],
                                        "max_damage": DIAMOND_HITS_REQUIRED,
                                    })

                            # THEN splatter blood on remaining blocks around crater
                            for creature in hit_creatures:
                                if not creature.alive:
                                    await self._splatter_blood(
                                        creature.x, creature.y, creature.z, blast
                                    )

                if hit:
                    break

            # Lifetime only if no collision this tick
            if not hit:
                proj.lifetime -= dt
                if proj.lifetime <= 0:
                    proj.alive = False

        # Remove dead projectiles
        self.projectiles = [p for p in self.projectiles if p.alive]

    async def tick_respawns(self, dt):
        """Handle respawn timers for dead players."""
        players = self.network.players
        for pid, player in list(players.items()):
            if not getattr(player, 'is_dead', False):
                continue

            player.respawn_timer -= dt
            if player.respawn_timer <= 0:
                player.is_dead = False
                player.hp = player.max_hp

                # Respawn at spawn point
                spawn_x, spawn_z = 8, 8
                spawn_y = self.world.find_spawn_y(spawn_x, spawn_z)
                player.x = float(spawn_x)
                player.y = float(spawn_y)
                player.z = float(spawn_z)

                await self.network.broadcast({
                    "type": "player_respawn",
                    "id": pid,
                    "x": player.x,
                    "y": player.y,
                    "z": player.z,
                    "hp": player.hp,
                })
                logger.info(f"{player.name} respawned")

    async def _splatter_blood(self, cx, cy, cz, blast_radius):
        """Mark nearby solid blocks with blood stain metadata after explosion."""
        import random
        icx = int(math.floor(cx))
        icy = int(math.floor(cy))
        icz = int(math.floor(cz))
        # Scan wider than blast so blood lands on crater walls
        radius = blast_radius + 3
        logger.info(f"Blood splatter at ({icx},{icy},{icz}) radius={radius}")
        candidates = []
        for bx in range(icx - radius, icx + radius + 1):
            for by in range(max(1, icy - radius), icy + radius + 1):
                for bz in range(icz - radius, icz + radius + 1):
                    dx = bx - icx
                    dy = by - icy
                    dz = bz - icz
                    dist_sq = dx * dx + dy * dy + dz * dz
                    if dist_sq > radius * radius:
                        continue
                    block = self.world.get_block(bx, by, bz)
                    if block == BLOCK_AIR or block == BLOCK_WATER:
                        continue
                    # Only stain blocks that have at least one air face (visible surface)
                    for nx, ny, nz in [(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)]:
                        nb = self.world.get_block(bx + nx, by + ny, bz + nz)
                        if nb == BLOCK_AIR:
                            candidates.append((bx, by, bz, dist_sq))
                            break

        logger.info(f"Blood candidates: {len(candidates)}")
        # Sort by distance, take many blocks (closer = guaranteed, farther = random)
        candidates.sort(key=lambda c: c[3])
        stained = []
        for bx, by, bz, dist_sq in candidates:
            # Close blocks always stained, further away random chance
            dist = math.sqrt(dist_sq)
            chance = max(0.3, 1.0 - dist / radius)
            if random.random() < chance:
                meta = self.world.get_metadata(bx, by, bz)
                if not (meta & META_BLOOD):  # avoid duplicate
                    self.world.set_metadata(bx, by, bz, meta | META_BLOOD)
                    stained.append({"x": bx, "y": by, "z": bz})

        logger.info(f"Blood stained: {len(stained)} blocks")
        if stained:
            await self.network.broadcast({
                "type": "blood_stain",
                "blocks": stained,
            })
