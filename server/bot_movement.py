"""Bot movement: pathfinding, wandering, following players, gravity."""

import math
import random
import heapq
from server.config import (
    CHUNK_HEIGHT, BLOCK_AIR, BLOCK_WATER, BOT_MOVE_SPEED,
)


class BotMovement:
    """Handles bot position updates, pathfinding, and gravity."""

    def __init__(self, world):
        self.world = world

    def find_path(self, start_x, start_y, start_z, goal_x, goal_y, goal_z,
                  max_iterations=200):
        """A* pathfinding on the voxel grid. Returns list of (x, y, z) waypoints."""
        sx, sy, sz = int(start_x), int(start_y), int(start_z)
        gx, gy, gz = int(goal_x), int(goal_y), int(goal_z)

        sy = max(1, min(CHUNK_HEIGHT - 2, sy))
        gy = max(1, min(CHUNK_HEIGHT - 2, gy))

        if (sx, sz) == (gx, gz):
            return [(gx, gy, gz)]

        def heuristic(x, y, z):
            return abs(x - gx) + abs(y - gy) + abs(z - gz)

        def is_walkable(x, y, z):
            if y < 1 or y >= CHUNK_HEIGHT - 1:
                return False
            below = self.world.get_block(x, y - 1, z)
            at_feet = self.world.get_block(x, y, z)
            at_head = self.world.get_block(x, y + 1, z)
            return (below != BLOCK_AIR and below != BLOCK_WATER and
                    at_feet in (BLOCK_AIR, BLOCK_WATER) and
                    at_head in (BLOCK_AIR, BLOCK_WATER))

        open_set = [(heuristic(sx, sy, sz), 0, sx, sy, sz)]
        came_from = {}
        g_score = {(sx, sy, sz): 0}
        iterations = 0

        while open_set and iterations < max_iterations:
            iterations += 1
            _, cost, cx, cy, cz = heapq.heappop(open_set)

            if abs(cx - gx) <= 1 and abs(cz - gz) <= 1 and abs(cy - gy) <= 1:
                path = [(cx, cy, cz)]
                pos = (cx, cy, cz)
                while pos in came_from:
                    pos = came_from[pos]
                    path.append(pos)
                path.reverse()
                return path

            for dx, dz in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
                nx, nz = cx + dx, cz + dz
                for dy in [0, 1, -1]:
                    ny = cy + dy
                    if is_walkable(nx, ny, nz):
                        new_cost = g_score[(cx, cy, cz)] + 1 + abs(dy) * 0.5
                        key = (nx, ny, nz)
                        if key not in g_score or new_cost < g_score[key]:
                            g_score[key] = new_cost
                            priority = new_cost + heuristic(nx, ny, nz)
                            heapq.heappush(open_set, (priority, new_cost, nx, ny, nz))
                            came_from[key] = (cx, cy, cz)
                        break

        return []

    def compute_wander_target(self, current_x, current_z, radius=8):
        """Pick a random walkable position near current location."""
        for _ in range(10):
            tx = current_x + random.uniform(-radius, radius)
            tz = current_z + random.uniform(-radius, radius)
            ty = self._find_ground_y(int(tx), int(tz))
            if ty is not None:
                return (tx, float(ty), tz)
        return None

    def _find_ground_y(self, wx, wz):
        """Find the Y to stand on at world (wx, wz)."""
        for y in range(CHUNK_HEIGHT - 1, 0, -1):
            block = self.world.get_block(wx, y, wz)
            if block != BLOCK_AIR and block != BLOCK_WATER:
                return y + 1
        return None

    def apply_gravity(self, bot_x, bot_y, bot_z, dt):
        """Apply gravity to bot. Returns new_y."""
        ix = int(math.floor(bot_x))
        iz = int(math.floor(bot_z))
        iy = int(math.floor(bot_y))

        block_at = self.world.get_block(ix, iy, iz)
        block_below = self.world.get_block(ix, iy - 1, iz)

        if block_at != BLOCK_AIR and block_at != BLOCK_WATER:
            return float(iy + 1)
        elif block_below != BLOCK_AIR and block_below != BLOCK_WATER:
            return bot_y
        else:
            new_y = bot_y - 12.0 * dt
            new_iy = int(math.floor(new_y))
            for check_y in range(iy, max(0, new_iy - 1), -1):
                below = self.world.get_block(ix, check_y - 1, iz)
                if below != BLOCK_AIR and below != BLOCK_WATER:
                    return float(check_y)
            return max(1.0, new_y)

    def step_toward(self, bot_x, bot_y, bot_z, target_x, target_y, target_z, dt):
        """Move one step toward target with gravity. Returns (new_x, new_y, new_z, arrived)."""
        dx = target_x - bot_x
        dz = target_z - bot_z
        dist = math.sqrt(dx * dx + dz * dz)

        if dist < 0.3:
            return target_x, target_y, target_z, True

        speed = BOT_MOVE_SPEED * dt
        if dist > 0:
            move_x = (dx / dist) * min(speed, dist)
            move_z = (dz / dist) * min(speed, dist)
        else:
            move_x = move_z = 0

        new_x = bot_x + move_x
        new_z = bot_z + move_z

        new_y = self.apply_gravity(new_x, bot_y, new_z, dt)

        return new_x, new_y, new_z, False
