"""Creature system: rabbits and wolves with AI, physics, spawn/despawn."""

import math
import random
import uuid
import logging

from server.config import (
    CHUNK_HEIGHT, BLOCK_AIR, BLOCK_WATER, BLOCK_GRASS,
    CREATURE_SPAWN_RADIUS, CREATURE_DESPAWN_RADIUS,
    CREATURE_MAX_PER_AREA, RABBIT_SPEED, RABBIT_HP,
    WOLF_MAX, WOLF_SPAWN_RABBIT_THRESHOLD,
    WOLF_SPEED, WOLF_HP, WOLF_DAMAGE,
    WOLF_ATTACK_RANGE, WOLF_DETECT_RANGE, WOLF_RABBIT_HUNT_RANGE,
    WOLF_EAT_DURATION, WOLF_ATTACK_COOLDOWN,
    PLAYER_MAX_HP, PLAYER_RESPAWN_TIME,
)

logger = logging.getLogger("creature")


# Color variants for rabbits (white-ish palette)
RABBIT_COLOR_VARIANTS = [
    0,  # pure white
    1,  # off-white / cream
    2,  # light grey
    3,  # pinkish white
]


class Creature:
    """A single creature entity."""

    def __init__(self, x, y, z, creature_type="rabbit"):
        self.id = str(uuid.uuid4())[:8]
        self.type = creature_type
        self.x, self.y, self.z = float(x), float(y), float(z)
        self.vx, self.vy, self.vz = 0.0, 0.0, 0.0
        self.yaw = random.random() * math.pi * 2

        # Type-specific stats
        if creature_type == "wolf":
            self.hp = WOLF_HP
            self.speed = WOLF_SPEED
        else:
            self.hp = RABBIT_HP
            self.speed = RABBIT_SPEED

        self.alive = True
        self.state = "idle"  # idle, walking, jumping, fleeing, hunting, eating, aggressive
        self.state_timer = random.uniform(1.0, 3.0)
        self.grounded = False
        self.water_timer = 0.0  # time spent in water (drowns after 5s)
        self.in_water = False
        self.drowned = False     # dead in water, floating corpse
        self.drowned_timer = 0.0 # time since drowned (despawn after 20s)
        self.color_variant = random.choice(RABBIT_COLOR_VARIANTS) if creature_type == "rabbit" else 0
        # Bot command override
        self.command = None          # None | "move_to" | "follow" | "encircle" | "scatter"
        self.command_target = None   # (x,y,z) or player_id depending on command
        self.command_params = {}
        self.command_timer = 0.0
        # Squeeze-through-legs mechanic
        self.squeeze_cooldown = 0.0
        self.squeeze_target_id = None
        # Wolf-specific state
        self.hunt_target_id = None      # creature id being hunted
        self.attack_target_id = None    # player id being attacked
        self.eat_timer = 0.0            # eating countdown
        self.attack_cooldown = 0.0      # melee attack cooldown

    def to_dict(self):
        d = {
            "id": self.id,
            "type": self.type,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "z": round(self.z, 2),
            "yaw": round(self.yaw, 2),
            "hp": self.hp,
            "color_variant": self.color_variant,
        }
        if self.drowned:
            d["drowned"] = True
        if self.type == "wolf" and self.state == "eating":
            d["state"] = "eating"
        return d


class CreatureManager:
    """Manages all active creatures: AI, physics, spawning, despawning."""

    def __init__(self, world, network_module):
        self.world = world
        self.network = network_module
        self.creatures = {}  # id -> Creature
        self.spawn_timer = 0.0

    async def tick(self, dt):
        """Update all creatures: AI, physics, spawn/despawn."""
        players = self.network.players
        if not players:
            return

        # Spawn check every 2s
        self.spawn_timer += dt
        if self.spawn_timer >= 2.0:
            self.spawn_timer = 0.0
            await self._try_spawn(players)
            await self._try_spawn_wolf()
            await self._despawn_distant(players)

        updates = []
        dead = []

        for c in list(self.creatures.values()):
            if not c.alive:
                dead.append(c)
                continue
            if c.drowned:
                # Drowned: only float, no AI
                self._update_drowned(c, dt)
            elif c.type == "wolf":
                await self._update_wolf_ai(c, dt)
                self._update_physics(c, dt)
            else:
                self._update_ai(c, dt)
                self._update_physics(c, dt)
            updates.append(c.to_dict())

        # Remove dead (killed by projectile, not drowned)
        for c in dead:
            if c.drowned:
                # Drowned corpse despawned: quiet removal
                await self.network.broadcast({
                    "type": "creature_despawn",
                    "id": c.id,
                })
            else:
                # Killed: particle explosion
                killer_id = getattr(c, '_killed_by', None)
                await self.network.broadcast({
                    "type": "creature_death",
                    "id": c.id,
                    "x": c.x, "y": c.y, "z": c.z,
                    "killer_id": killer_id,
                })
            self.creatures.pop(c.id, None)

        # Broadcast positions
        if updates:
            await self.network.broadcast({
                "type": "creature_updates",
                "creatures": updates,
            })

    def damage(self, creature_id, amount):
        """Apply damage. Returns creature if killed, None otherwise."""
        c = self.creatures.get(creature_id)
        if not c or not c.alive:
            return None
        c.hp -= amount
        if c.hp <= 0:
            c.alive = False
            return c
        return None

    def set_command_radius(self, center_x, center_z, radius, command,
                           target=None, params=None, duration=30.0):
        """Set a behavior override on all creatures within radius of a point."""
        count = 0
        r_sq = radius * radius
        for c in self.creatures.values():
            if not c.alive or c.drowned:
                continue
            dx = c.x - center_x
            dz = c.z - center_z
            if dx * dx + dz * dz <= r_sq:
                c.command = command
                c.command_target = target
                c.command_params = params or {}
                c.command_timer = duration
                count += 1
        return count

    def _execute_command(self, c, dt):
        """Execute bot-issued command for this creature."""
        if c.command == "move_to":
            if not c.command_target or not isinstance(c.command_target, tuple):
                c.command = None
                return
            tx, ty, tz = c.command_target
            dx = tx - c.x
            dz = tz - c.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist > 0.5:
                speed = RABBIT_SPEED * 1.5
                c.vx = (dx / dist) * speed
                c.vz = (dz / dist) * speed
                c.yaw = math.atan2(-dx, -dz)
                c.state = "walking"
            else:
                c.vx *= 0.5
                c.vz *= 0.5
                c.state = "idle"

        elif c.command == "encircle":
            player = self.network.players.get(c.command_target)
            if not player:
                c.command = None
                return
            radius = c.command_params.get("radius", 4.0)
            angle = (hash(c.id) % 360) * math.pi / 180.0
            tx = player.x + math.cos(angle) * radius
            tz = player.z + math.sin(angle) * radius
            dx = tx - c.x
            dz = tz - c.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist > 0.5:
                speed = RABBIT_SPEED * 1.8
                c.vx = (dx / dist) * speed
                c.vz = (dz / dist) * speed
                c.yaw = math.atan2(-dx, -dz)
                c.state = "walking"
            else:
                # Face the player
                px = player.x - c.x
                pz = player.z - c.z
                c.yaw = math.atan2(-px, -pz)
                c.vx *= 0.3
                c.vz *= 0.3
                c.state = "idle"

        elif c.command == "follow":
            player = self.network.players.get(c.command_target)
            if not player:
                c.command = None
                return
            dx = player.x - c.x
            dz = player.z - c.z
            dist = math.sqrt(dx * dx + dz * dz)
            follow_dist = c.command_params.get("distance", 3.0)
            if dist > follow_dist:
                speed = RABBIT_SPEED * 1.5
                c.vx = (dx / dist) * speed
                c.vz = (dz / dist) * speed
                c.yaw = math.atan2(-dx, -dz)
                c.state = "walking"
            else:
                c.vx *= 0.5
                c.vz *= 0.5
                c.state = "idle"

        elif c.command == "scatter":
            # Flee in a random direction (set once, keep going)
            if c.state != "fleeing":
                c.yaw = random.random() * math.pi * 2
                c.state = "fleeing"
            speed = RABBIT_SPEED * 2.0
            c.vx = -math.sin(c.yaw) * speed
            c.vz = -math.cos(c.yaw) * speed

    def get_creature_at(self, x, y, z, radius=0.8):
        """Find creature near position (for projectile hit detection)."""
        for c in self.creatures.values():
            if not c.alive or c.drowned:
                continue
            dx = c.x - x
            dy = (c.y + 0.2) - y  # center of rabbit
            dz = c.z - z
            if dx * dx + dy * dy + dz * dz < radius * radius:
                return c
        return None

    def get_creatures_in_radius(self, x, y, z, radius):
        """Find ALL creatures within radius (for explosion area damage)."""
        result = []
        r_sq = radius * radius
        for c in self.creatures.values():
            if not c.alive or c.drowned:
                continue
            dx = c.x - x
            dy = (c.y + 0.2) - y
            dz = c.z - z
            if dx * dx + dy * dy + dz * dz < r_sq:
                result.append(c)
        return result

    # ---- Drowned floating ----

    def _update_drowned(self, c, dt):
        """Drowned/killed creature: lie on ground or float at water surface, despawn after 20s."""
        c.drowned_timer += dt
        if c.drowned_timer >= 20.0:
            c.alive = False
            return

        # No movement
        c.vx = 0.0
        c.vz = 0.0
        c.vy = 0.0

        fx = int(math.floor(c.x))
        fz = int(math.floor(c.z))
        block_at = self.world.get_block(fx, int(math.floor(c.y)), fz)

        if block_at == BLOCK_WATER:
            # In water: float at surface
            scan_y = int(math.floor(c.y))
            while scan_y > 0 and self.world.get_block(fx, scan_y, fz) != BLOCK_WATER:
                scan_y -= 1
            while self.world.get_block(fx, scan_y + 1, fz) == BLOCK_WATER:
                scan_y += 1
            meta = self.world.get_metadata(fx, scan_y, fz)
            level = meta & 0x07
            if level == 0:
                level = 7
            target_y = float(scan_y) + (level / 8.0) - 0.1
            c.y += (target_y - c.y) * min(1.0, 4.0 * dt)
        else:
            # On land (killed by wolf): stay on ground, apply gravity
            ground_y = int(math.floor(c.y))
            block_below = self.world.get_block(fx, ground_y - 1, fz)
            if block_below == BLOCK_AIR or block_below == BLOCK_WATER:
                c.y -= 4.0 * dt  # simple gravity

    # ---- AI ----

    def _update_ai(self, c, dt):
        """State machine with flee behavior: idle/walk/jump/flee."""
        # Tick down squeeze cooldown
        if c.squeeze_cooldown > 0:
            c.squeeze_cooldown -= dt

        # Bot command override: skip normal AI while commanded
        if c.command is not None:
            c.command_timer -= dt
            if c.command_timer <= 0:
                c.command = None
                c.command_target = None
                c.command_params = {}
            else:
                self._execute_command(c, dt)
                return

        players = self.network.players

        # Check for nearby wolves -> flee (higher priority than player flee)
        wolf_flee_range = 12.0
        wolf_flee_dx, wolf_flee_dz = 0.0, 0.0
        for other in self.creatures.values():
            if other.type != "wolf" or not other.alive or other.drowned:
                continue
            wdx = c.x - other.x
            wdz = c.z - other.z
            wdist_sq = wdx * wdx + wdz * wdz
            if wdist_sq < wolf_flee_range * wolf_flee_range and wdist_sq > 0.01:
                wdist = math.sqrt(wdist_sq)
                # Accumulate flee vectors (flee from all nearby wolves)
                wolf_flee_dx += wdx / wdist
                wolf_flee_dz += wdz / wdist

        if wolf_flee_dx != 0 or wolf_flee_dz != 0:
            # Normalize
            norm = math.sqrt(wolf_flee_dx * wolf_flee_dx + wolf_flee_dz * wolf_flee_dz)
            if norm > 0.01:
                wolf_flee_dx /= norm
                wolf_flee_dz /= norm
            c.state = "fleeing"
            flee_speed = RABBIT_SPEED * 2.5
            c.yaw = math.atan2(-wolf_flee_dx, -wolf_flee_dz)
            c.vx = wolf_flee_dx * flee_speed
            c.vz = wolf_flee_dz * flee_speed
            # Jump over obstacles
            if c.grounded:
                feet_y = int(math.floor(c.y))
                ahead_x = int(math.floor(c.x + wolf_flee_dx * 0.7))
                ahead_z = int(math.floor(c.z + wolf_flee_dz * 0.7))
                block_ahead = self.world.get_block(ahead_x, feet_y, ahead_z)
                if block_ahead != BLOCK_AIR and block_ahead != BLOCK_WATER:
                    c.vy = 8.5
            return

        # Check for nearby players -> flee
        flee_range = 8.0
        nearest_dist_sq = flee_range * flee_range
        flee_dx, flee_dz = 0.0, 0.0
        nearest_player = None
        for p in players.values():
            if getattr(p, 'is_dead', False):
                continue
            # Skip the player we're squeezing through (first second)
            if c.squeeze_cooldown > 4.0 and c.squeeze_target_id == p.id:
                continue
            pdx = c.x - p.x
            pdz = c.z - p.z
            dist_sq = pdx * pdx + pdz * pdz
            if dist_sq < nearest_dist_sq and dist_sq > 0.01:
                nearest_dist_sq = dist_sq
                dist = math.sqrt(dist_sq)
                flee_dx = pdx / dist
                flee_dz = pdz / dist
                nearest_player = p

        if flee_dx != 0 or flee_dz != 0:
            # Flee: run away from closest player
            c.state = "fleeing"
            flee_speed = RABBIT_SPEED * 2.2

            # Check if direct flee path is blocked (corner detection)
            feet_y = int(math.floor(c.y))
            direct_blocked_x = self.world.get_block(
                int(math.floor(c.x + flee_dx * 0.7)), feet_y,
                int(math.floor(c.z))) not in (BLOCK_AIR, BLOCK_WATER)
            direct_blocked_z = self.world.get_block(
                int(math.floor(c.x)), feet_y,
                int(math.floor(c.z + flee_dz * 0.7))) not in (BLOCK_AIR, BLOCK_WATER)

            if direct_blocked_x or direct_blocked_z:
                # Blocked in at least one axis — scan 8 compass directions
                # Check both at ground level and one block above (can jump)
                best_dx, best_dz = 0.0, 0.0
                best_score = -999.0
                for angle_i in range(8):
                    ang = angle_i * math.pi / 4.0
                    try_dx = math.cos(ang)
                    try_dz = math.sin(ang)
                    tx = int(math.floor(c.x + try_dx * 0.7))
                    tz = int(math.floor(c.z + try_dz * 0.7))
                    clear_ground = (self.world.get_block(tx, feet_y, tz) in (BLOCK_AIR, BLOCK_WATER) and
                                    self.world.get_block(tx, feet_y + 1, tz) in (BLOCK_AIR, BLOCK_WATER))
                    clear_above = (self.world.get_block(tx, feet_y + 1, tz) in (BLOCK_AIR, BLOCK_WATER) and
                                   self.world.get_block(tx, feet_y + 2, tz) in (BLOCK_AIR, BLOCK_WATER))
                    if clear_ground or clear_above:
                        # Score: prefer direction away from player, bonus for ground-level clear
                        dot = try_dx * flee_dx + try_dz * flee_dz
                        score = dot + (0.5 if clear_ground else 0.0)
                        if score > best_score:
                            best_score = score
                            best_dx = try_dx
                            best_dz = try_dz

                if best_score > -999.0:
                    flee_dx, flee_dz = best_dx, best_dz
                    # If chosen direction requires a jump (clear_above but not clear_ground)
                    if c.grounded:
                        chosen_tx = int(math.floor(c.x + best_dx * 0.7))
                        chosen_tz = int(math.floor(c.z + best_dz * 0.7))
                        chosen_ground = self.world.get_block(chosen_tx, feet_y, chosen_tz) in (BLOCK_AIR, BLOCK_WATER)
                        if not chosen_ground:
                            c.vy = 8.5  # jump to clear 1-block obstacle (peak ~1.8 blocks)
                else:
                    # Totally stuck: try squeeze between player's legs
                    if nearest_player and c.squeeze_cooldown <= 0:
                        pdist = math.sqrt(nearest_dist_sq)
                        if pdist < 3.0:
                            # Run TOWARD the player to squeeze through
                            squeeze_dx = nearest_player.x - c.x
                            squeeze_dz = nearest_player.z - c.z
                            sd = math.sqrt(squeeze_dx * squeeze_dx + squeeze_dz * squeeze_dz)
                            if sd > 0.01:
                                flee_dx = squeeze_dx / sd
                                flee_dz = squeeze_dz / sd
                                c.squeeze_cooldown = 5.0
                                c.squeeze_target_id = nearest_player.id
                                if c.grounded:
                                    c.vy = 3.0  # small hop while squeezing
                        else:
                            # Player too far for squeeze, random perpendicular + jump
                            side = random.choice([-1.0, 1.0])
                            flee_dx, flee_dz = -flee_dz * side, flee_dx * side
                            if c.grounded:
                                c.vy = 8.0
                    else:
                        # No player nearby or squeeze on cooldown: random perpendicular
                        side = random.choice([-1.0, 1.0])
                        flee_dx, flee_dz = -flee_dz * side, flee_dx * side
                        if c.grounded:
                            c.vy = 8.0

            c.yaw = math.atan2(-flee_dx, -flee_dz)
            c.state_timer = random.uniform(0.5, 1.5)
            # Always set flee velocity (even in air) to override wall-bounce
            c.vx = flee_dx * flee_speed
            c.vz = flee_dz * flee_speed
            # Jump when obstacle ahead in updated flee direction
            if c.grounded:
                ahead_x2 = int(math.floor(c.x + flee_dx * 0.7))
                ahead_z2 = int(math.floor(c.z + flee_dz * 0.7))
                block_ahead = self.world.get_block(ahead_x2, feet_y, ahead_z2)
                if block_ahead != BLOCK_AIR and block_ahead != BLOCK_WATER:
                    # Only jump if there's clearance above the obstacle
                    above1 = self.world.get_block(ahead_x2, feet_y + 1, ahead_z2)
                    above2 = self.world.get_block(ahead_x2, feet_y + 2, ahead_z2)
                    if above1 in (BLOCK_AIR, BLOCK_WATER) and above2 in (BLOCK_AIR, BLOCK_WATER):
                        c.vy = 8.5  # jump to clear 1-block obstacle (peak ~1.8 blocks)
            return

        c.state_timer -= dt
        if c.state_timer <= 0:
            if c.state in ("idle", "fleeing"):
                r = random.random()
                if r < 0.70:
                    c.state = "walking"
                    c.yaw = random.random() * math.pi * 2
                    c.state_timer = random.uniform(2.0, 5.0)
                elif r < 0.85 and c.grounded:
                    c.state = "jumping"
                    c.state_timer = 0.6
                    c.vy = 3.5
                    c.yaw += random.uniform(-0.5, 0.5)
                else:
                    c.state = "idle"
                    c.state_timer = random.uniform(2.0, 4.0)
            elif c.state == "walking":
                c.state = "idle"
                c.state_timer = random.uniform(2.0, 5.0)
            elif c.state == "jumping":
                c.state = "idle"
                c.state_timer = random.uniform(2.0, 4.0)

        # Movement
        if c.state == "walking" and c.grounded:
            c.vx = -math.sin(c.yaw) * RABBIT_SPEED
            c.vz = -math.cos(c.yaw) * RABBIT_SPEED
        elif c.state == "idle":
            c.vx *= 0.85
            c.vz *= 0.85

    # ---- Physics ----

    def _update_physics(self, c, dt):
        """Gravity + ground/wall collision + water buoyancy/drowning."""

        # === UNSTUCK: if rabbit is inside a solid block, push upward ===
        fx = int(math.floor(c.x))
        fy = int(math.floor(c.y))
        fz = int(math.floor(c.z))
        if self.world.get_block(fx, fy, fz) not in (BLOCK_AIR, BLOCK_WATER):
            for push_y in range(fy + 1, fy + 10):
                if self.world.get_block(fx, push_y, fz) in (BLOCK_AIR, BLOCK_WATER):
                    c.y = float(push_y)
                    c.vy = 0
                    c.grounded = False
                    break

        c.vy -= 20.0 * dt  # gravity
        # Clamp downward velocity to prevent phasing through blocks
        if c.vy < -15.0:
            c.vy = -15.0

        # Horizontal movement with wall collision BEFORE applying
        new_x = c.x + c.vx * dt
        new_z = c.z + c.vz * dt

        feet_y_check = int(math.floor(c.y))
        mid_y_check = int(math.floor(c.y + 0.2))
        head_y_check = int(math.floor(c.y + 0.45))

        # When jumping (airborne, moving up), skip feet-level collision
        # so the rabbit can actually clear 1-block obstacles
        if not c.grounded and c.vy > 0:
            check_heights = [mid_y_check, head_y_check]
        else:
            check_heights = [feet_y_check, mid_y_check, head_y_check]

        # Body half-width for collision margin
        hw = 0.15

        # Check X movement (test at multiple heights and with body width)
        x_blocked = False
        for test_z_off in [-hw, hw]:
            tz = int(math.floor(c.z + test_z_off))
            bx_test = int(math.floor(new_x + (hw if c.vx > 0 else -hw)))
            for yy in check_heights:
                if self.world.get_block(bx_test, yy, tz) not in (BLOCK_AIR, BLOCK_WATER):
                    x_blocked = True
                    break
            if x_blocked:
                break

        # Check Z movement (test at multiple heights and with body width)
        z_blocked = False
        for test_x_off in [-hw, hw]:
            tx = int(math.floor(c.x + test_x_off))
            bz_test = int(math.floor(new_z + (hw if c.vz > 0 else -hw)))
            for yy in check_heights:
                if self.world.get_block(tx, yy, bz_test) not in (BLOCK_AIR, BLOCK_WATER):
                    z_blocked = True
                    break
            if z_blocked:
                break

        # Save original velocity before blocking (needed for dodge)
        orig_vx = c.vx
        orig_vz = c.vz

        if x_blocked:
            c.vx = 0
        else:
            c.x = new_x

        if z_blocked:
            c.vz = 0
        else:
            c.z = new_z

        # If blocked while fleeing, dodge sideways using ORIGINAL velocity
        if (x_blocked or z_blocked) and c.state == "fleeing":
            side = random.choice([-1.0, 1.0])
            if x_blocked and z_blocked:
                # Corner: try perpendicular to original flee direction
                c.vx = -orig_vz * side
                c.vz = orig_vx * side
            elif z_blocked:
                c.vx = -orig_vz * side
            elif x_blocked:
                c.vz = orig_vx * side
            c.yaw += side * math.pi / 2

        # Apply vertical movement
        c.y += c.vy * dt

        # Ground collision: scan upward if inside solid to fully unstick
        fx = int(math.floor(c.x))
        fz = int(math.floor(c.z))
        feet_y = int(math.floor(c.y))
        block_at = self.world.get_block(fx, feet_y, fz)
        block_below = self.world.get_block(fx, feet_y - 1, fz)

        if block_at != BLOCK_AIR and block_at != BLOCK_WATER:
            # Scan upward to find first free block
            land_y = feet_y + 1
            for scan in range(feet_y + 1, feet_y + 8):
                if self.world.get_block(fx, scan, fz) in (BLOCK_AIR, BLOCK_WATER):
                    land_y = scan
                    break
            c.y = float(land_y)
            c.vy = 0
            c.grounded = True
        elif block_below != BLOCK_AIR and block_below != BLOCK_WATER and c.vy <= 0:
            c.y = float(feet_y)
            c.vy = 0
            c.grounded = True
        else:
            c.grounded = False

        # Water check AFTER ground correction (re-sample at corrected position)
        feet_y = int(math.floor(c.y))
        block_at = self.world.get_block(fx, feet_y, fz)
        block_below = self.world.get_block(fx, feet_y - 1, fz)

        if block_at == BLOCK_WATER or block_below == BLOCK_WATER:
            c.in_water = True
            c.water_timer += dt
            # Buoyancy: push upward to float at surface
            c.vy = 1.5  # gentle float up
            # Slow horizontal movement in water
            c.vx *= 0.90
            c.vz *= 0.90
            c.grounded = False
            # Drown after 5 seconds
            if c.water_timer >= 5.0:
                c.drowned = True
                c.vx = 0.0
                c.vz = 0.0
                return
        else:
            c.in_water = False
            c.water_timer = 0.0

        # Clamp Y
        if c.y < 1:
            c.y = 1.0
            c.vy = 0

    # ---- Wolf AI ----

    async def _update_wolf_ai(self, c, dt):
        """Wolf state machine: hunting rabbits, eating, attacking nearby players, roaming."""
        c.attack_cooldown = max(0, c.attack_cooldown - dt)
        players = self.network.players

        # Priority 1: Check for nearby players -> aggressive
        nearest_player = None
        nearest_player_dist = WOLF_DETECT_RANGE
        for p in players.values():
            if getattr(p, 'is_bot', False) or getattr(p, 'is_dead', False):
                continue
            dx = c.x - p.x
            dz = c.z - p.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist < nearest_player_dist:
                nearest_player_dist = dist
                nearest_player = p

        if nearest_player and c.state != "eating":
            c.state = "aggressive"
            c.attack_target_id = nearest_player.id
            dx = nearest_player.x - c.x
            dz = nearest_player.z - c.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist > 0.1:
                c.yaw = math.atan2(-dx, -dz)
                c.vx = (dx / dist) * WOLF_SPEED * 1.2
                c.vz = (dz / dist) * WOLF_SPEED * 1.2
            # Melee attack if in range
            if dist < WOLF_ATTACK_RANGE and c.attack_cooldown <= 0:
                c.attack_cooldown = WOLF_ATTACK_COOLDOWN
                await self._wolf_melee_player(c, nearest_player)
            # Jump over obstacles
            if c.grounded:
                feet_y = int(math.floor(c.y))
                ahead_x = int(math.floor(c.x + (dx / dist) * 0.7)) if dist > 0.1 else int(math.floor(c.x))
                ahead_z = int(math.floor(c.z + (dz / dist) * 0.7)) if dist > 0.1 else int(math.floor(c.z))
                block_ahead = self.world.get_block(ahead_x, feet_y, ahead_z)
                if block_ahead != BLOCK_AIR and block_ahead != BLOCK_WATER:
                    c.vy = 8.5
            return

        # If eating, count down the timer
        if c.state == "eating":
            c.eat_timer -= dt
            c.vx *= 0.5
            c.vz *= 0.5
            if c.eat_timer <= 0:
                c.state = "idle"
                c.state_timer = random.uniform(0.5, 2.0)
            return

        # Priority 2: Hunt rabbits
        nearest_rabbit = None
        nearest_rabbit_dist = WOLF_RABBIT_HUNT_RANGE
        for other in self.creatures.values():
            if other.type != "rabbit" or not other.alive or other.drowned:
                continue
            dx = other.x - c.x
            dz = other.z - c.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist < nearest_rabbit_dist:
                nearest_rabbit_dist = dist
                nearest_rabbit = other

        if nearest_rabbit:
            c.state = "hunting"
            c.hunt_target_id = nearest_rabbit.id
            dx = nearest_rabbit.x - c.x
            dz = nearest_rabbit.z - c.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist > 0.1:
                c.yaw = math.atan2(-dx, -dz)
                c.vx = (dx / dist) * WOLF_SPEED
                c.vz = (dz / dist) * WOLF_SPEED
            # Kill rabbit if close enough — leave corpse lying on ground
            if dist < 1.5:
                nearest_rabbit.hp = 0
                nearest_rabbit.drowned = True  # reuse drowned visual (rolls on side)
                nearest_rabbit.drowned_timer = 0.0
                nearest_rabbit.vx = 0
                nearest_rabbit.vz = 0
                nearest_rabbit.vy = 0
                nearest_rabbit._killed_by = f"wolf_{c.id}"
                c.state = "eating"
                c.eat_timer = WOLF_EAT_DURATION
                c.vx = 0
                c.vz = 0
            # Jump over obstacles
            if c.grounded and dist > 0.1:
                feet_y = int(math.floor(c.y))
                ahead_x = int(math.floor(c.x + (dx / dist) * 0.7))
                ahead_z = int(math.floor(c.z + (dz / dist) * 0.7))
                block_ahead = self.world.get_block(ahead_x, feet_y, ahead_z)
                if block_ahead != BLOCK_AIR and block_ahead != BLOCK_WATER:
                    c.vy = 8.5
            return

        # No targets: roam constantly (wolves never idle for long)
        c.state_timer -= dt
        if c.state_timer <= 0:
            c.state = "walking"
            c.yaw = random.random() * math.pi * 2
            c.state_timer = random.uniform(3.0, 8.0)

        if c.state == "walking" and c.grounded:
            c.vx = -math.sin(c.yaw) * WOLF_SPEED * 0.6
            c.vz = -math.cos(c.yaw) * WOLF_SPEED * 0.6
        else:
            c.vx *= 0.9
            c.vz *= 0.9

    async def _wolf_melee_player(self, wolf, player):
        """Wolf deals melee damage to a player."""
        player.hp = max(0, player.hp - WOLF_DAMAGE)
        await self.network.broadcast({
            "type": "player_hp",
            "id": player.id,
            "hp": player.hp,
            "max_hp": player.max_hp,
        })
        if player.hp <= 0:
            player.is_dead = True
            player.respawn_timer = PLAYER_RESPAWN_TIME
            await self.network.broadcast({
                "type": "player_death",
                "id": player.id,
                "name": player.name,
                "killer": "Loup",
            })
            logger.info(f"{player.name} killed by wolf")

    # ---- Wolf Spawning ----

    async def _try_spawn_wolf(self):
        """Spawn wolf automatically when >= WOLF_SPAWN_RABBIT_THRESHOLD rabbits alive."""
        rabbit_count = sum(1 for c in self.creatures.values()
                          if c.type == "rabbit" and c.alive and not c.drowned)
        wolf_count = sum(1 for c in self.creatures.values()
                         if c.type == "wolf" and c.alive and not c.drowned)

        if rabbit_count < WOLF_SPAWN_RABBIT_THRESHOLD:
            return
        if wolf_count >= WOLF_MAX:
            return

        # Find average position of rabbits to spawn wolf nearby
        rx_sum, rz_sum, n = 0.0, 0.0, 0
        for c in self.creatures.values():
            if c.type == "rabbit" and c.alive and not c.drowned:
                rx_sum += c.x
                rz_sum += c.z
                n += 1
        if n == 0:
            return

        avg_x = rx_sum / n
        avg_z = rz_sum / n
        # Offset randomly 10-20 blocks from average rabbit position
        angle = random.random() * math.pi * 2
        dist = random.uniform(10, 20)
        sx = int(avg_x + math.cos(angle) * dist)
        sz = int(avg_z + math.sin(angle) * dist)
        sy = self.world.find_spawn_y(sx, sz)

        wolf = Creature(sx, sy, sz, creature_type="wolf")
        self.creatures[wolf.id] = wolf
        logger.info(f"Spawned wolf {wolf.id} at ({sx}, {sy}, {sz}) — {rabbit_count} rabbits alive")

        await self.network.broadcast({
            "type": "creature_spawn",
            **wolf.to_dict(),
        })

    # ---- Spawning ----

    async def _try_spawn(self, players):
        """Spawn rabbits on grass near players."""
        if len(self.creatures) >= CREATURE_MAX_PER_AREA:
            return

        player_list = [
            p for p in players.values()
            if not getattr(p, "is_bot", False) and not getattr(p, "is_dead", False)
        ]
        if not player_list:
            return

        target = random.choice(player_list)
        angle = random.random() * math.pi * 2
        dist = random.uniform(15, CREATURE_SPAWN_RADIUS)
        sx = int(target.x + math.cos(angle) * dist)
        sz = int(target.z + math.sin(angle) * dist)
        sy = self.world.find_spawn_y(sx, sz)

        # Only spawn on grass
        surface = self.world.get_block(sx, sy - 1, sz)
        if surface != BLOCK_GRASS:
            return

        creature = Creature(sx, sy, sz)
        self.creatures[creature.id] = creature
        logger.info(f"Spawned rabbit {creature.id} at ({sx}, {sy}, {sz})")

        await self.network.broadcast({
            "type": "creature_spawn",
            **creature.to_dict(),
        })

    async def _despawn_distant(self, players):
        """Remove creatures too far from all players."""
        to_remove = []
        player_list = [p for p in players.values() if not getattr(p, "is_bot", False)]

        for cid, c in self.creatures.items():
            too_far = True
            for p in player_list:
                dx = c.x - p.x
                dz = c.z - p.z
                if dx * dx + dz * dz < CREATURE_DESPAWN_RADIUS ** 2:
                    too_far = False
                    break
            if too_far:
                to_remove.append(cid)

        for cid in to_remove:
            self.creatures.pop(cid, None)
            await self.network.broadcast({
                "type": "creature_despawn",
                "id": cid,
            })
