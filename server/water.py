"""Water fluid simulation: Minecraft-style BFS spreading."""

from server.config import (
    BLOCK_AIR, BLOCK_WATER, CHUNK_HEIGHT,
    WATER_SOURCE_LEVEL, WATER_MAX_UPDATES_PER_TICK,
)

# 4 horizontal neighbors
H_NEIGHBORS = [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)]
# All 6 neighbors
ALL_NEIGHBORS = [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0), (0, -1, 0)]


class WaterSimulator:
    def __init__(self, world, broadcast_fn):
        self.world = world
        self.broadcast = broadcast_fn
        self.dirty = set()  # set of (x, y, z) to recalculate

    def mark_dirty(self, x, y, z):
        """Mark a position and its neighbors for recalculation."""
        for dx, dy, dz in ALL_NEIGHBORS:
            nx, ny, nz = x + dx, y + dy, z + dz
            if 0 <= ny < CHUNK_HEIGHT:
                self.dirty.add((nx, ny, nz))
        self.dirty.add((x, y, z))

    async def tick(self):
        """Process dirty positions, propagate water."""
        if not self.dirty:
            return

        updates = []
        processed = 0
        next_dirty = set()

        # Sort by Y descending (water flows down first)
        positions = sorted(self.dirty, key=lambda p: -p[1])
        self.dirty.clear()

        for pos in positions:
            if processed >= WATER_MAX_UPDATES_PER_TICK:
                next_dirty.add(pos)
                continue
            result = self._process_position(pos[0], pos[1], pos[2], next_dirty)
            if result:
                updates.append(result)
                processed += 1

        self.dirty.update(next_dirty)

        if updates:
            await self._broadcast_updates(updates)

    def _process_position(self, x, y, z, next_dirty):
        """
        Recalculate water state at (x, y, z).
        Returns update dict if changed, None otherwise.
        """
        block = self.world.get_block(x, y, z)
        meta = self.world.get_metadata(x, y, z)
        current_level = meta & 0x07
        is_source = (meta & 0x08) != 0

        # Source blocks don't change - but they propagate
        if block == BLOCK_WATER and is_source:
            # Try to flow down first
            flowed_down = self._try_flow_down(x, y, z, next_dirty)
            # Only spread horizontally if water can't flow down
            if not flowed_down:
                self._try_flow_horizontal(x, y, z, WATER_SOURCE_LEVEL, next_dirty, force=True)
            return None

        # Solid block (not air, not water) - skip
        if block != BLOCK_AIR and block != BLOCK_WATER:
            return None

        # Calculate what level this position should have
        new_level = self._calc_level(x, y, z)

        # No change
        if block == BLOCK_WATER and not is_source and current_level == new_level:
            # Still propagate if water exists
            if new_level > 0:
                flowed_down = self._try_flow_down(x, y, z, next_dirty)
                if not flowed_down:
                    self._try_flow_horizontal(x, y, z, new_level, next_dirty)
            return None

        if block == BLOCK_AIR and new_level == 0:
            return None

        # Apply change
        if new_level > 0:
            self.world.set_water(x, y, z, new_level, is_source=False)
            flowed_down = self._try_flow_down(x, y, z, next_dirty)
            if not flowed_down:
                self._try_flow_horizontal(x, y, z, new_level, next_dirty)
                # Only dirty horizontal neighbors when water can't fall further
                self._mark_neighbors_dirty(x, y, z, next_dirty)
            return {"x": x, "y": y, "z": z, "block": BLOCK_WATER, "level": new_level}
        else:
            # Remove water
            if block == BLOCK_WATER:
                self.world.set_water(x, y, z, 0)
                self._mark_neighbors_dirty(x, y, z, next_dirty)
                return {"x": x, "y": y, "z": z, "block": BLOCK_AIR, "level": 0}

        return None

    def _calc_level(self, x, y, z):
        """Calculate what water level should be at this position based on neighbors."""
        # Check block above: if water above, this is a waterfall = level 7
        above_block = self.world.get_block(x, y + 1, z)
        if above_block == BLOCK_WATER:
            return WATER_SOURCE_LEVEL

        # Find max level from horizontal neighbors
        max_neighbor = 0
        for dx, dy, dz in H_NEIGHBORS:
            nx, ny, nz = x + dx, y + dy, z + dz
            nb = self.world.get_block(nx, ny, nz)
            if nb == BLOCK_WATER:
                nl = self.world.get_water_level(nx, ny, nz)
                if nl > max_neighbor:
                    max_neighbor = nl

        # New level = max neighbor - 1 (flow decreases)
        if max_neighbor > 1:
            return max_neighbor - 1
        return 0

    def _try_flow_down(self, x, y, z, next_dirty):
        """Try to make water flow downward. Returns True if it can flow down."""
        if y <= 0:
            return False
        below = self.world.get_block(x, y - 1, z)
        if below == BLOCK_AIR:
            next_dirty.add((x, y - 1, z))
            # Also re-check current position — it should lose water as it falls
            next_dirty.add((x, y, z))
            return True
        elif below == BLOCK_WATER:
            # Check if below could increase its level
            below_level = self.world.get_water_level(x, y - 1, z)
            if below_level < WATER_SOURCE_LEVEL:
                next_dirty.add((x, y - 1, z))
                next_dirty.add((x, y, z))
                return True
        return False

    def _try_flow_horizontal(self, x, y, z, level, next_dirty, force=False):
        """Try to spread water horizontally. Prefers vertical unless force=True."""
        if level <= 1:
            return
        # Flowing water prefers to fall rather than spread
        if not force:
            below = self.world.get_block(x, y - 1, z)
            if below == BLOCK_AIR or below == BLOCK_WATER:
                return

        for dx, dy, dz in H_NEIGHBORS:
            nx, nz = x + dx, z + dz
            nb = self.world.get_block(nx, y, nz)
            if nb == BLOCK_AIR:
                next_dirty.add((nx, y, nz))
            elif nb == BLOCK_WATER:
                nl = self.world.get_water_level(nx, y, nz)
                if nl < level - 1:
                    next_dirty.add((nx, y, nz))

    def _mark_neighbors_dirty(self, x, y, z, next_dirty):
        """Mark all neighbors as dirty for cascading updates."""
        for dx, dy, dz in ALL_NEIGHBORS:
            nx, ny, nz = x + dx, y + dy, z + dz
            if 0 <= ny < CHUNK_HEIGHT:
                nb = self.world.get_block(nx, ny, nz)
                if nb == BLOCK_AIR or nb == BLOCK_WATER:
                    next_dirty.add((nx, ny, nz))

    async def _broadcast_updates(self, updates):
        """Send batched water updates to all clients."""
        await self.broadcast({
            "type": "water_updates",
            "updates": updates,
        })
