"""World: manages all chunks, handles generation on demand."""

import math
import asyncio
from concurrent.futures import ThreadPoolExecutor
from server.config import (
    CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT, VIEW_RADIUS,
    DAY_NIGHT_CYCLE, DAY_DURATION,
    BLOCK_AIR, BLOCK_WATER,
)
from server.chunk import Chunk
from server.terrain import TerrainGenerator

# Thread pool for offloading CPU-bound chunk generation
_chunk_executor = ThreadPoolExecutor(max_workers=4)


class World:
    def __init__(self, seed):
        self.chunks = {}  # (cx, cz) -> Chunk
        self.generator = TerrainGenerator(seed)
        self._generating = set()  # chunks currently being generated

        # Day/night cycle
        self.day_night_enabled = DAY_NIGHT_CYCLE
        self.day_duration = DAY_DURATION
        self.world_time = 0.5  # start at noon (0.0=midnight, 0.5=noon)

    def update_time(self, dt):
        """Advance world time. Returns current time (0.0-1.0)."""
        if not self.day_night_enabled:
            return self.world_time
        self.world_time = (self.world_time + dt / self.day_duration) % 1.0
        return self.world_time

    def _generate_chunk_sync(self, cx, cz):
        """Generate a chunk synchronously (called from thread pool)."""
        chunk = Chunk(cx, cz)
        self.generator.generate_chunk(chunk)
        return chunk

    def get_chunk(self, cx, cz):
        """Get or generate chunk at (cx, cz) — synchronous."""
        key = (cx, cz)
        if key not in self.chunks:
            chunk = Chunk(cx, cz)
            self.generator.generate_chunk(chunk)
            self.chunks[key] = chunk
        return self.chunks[key]

    async def get_chunk_async(self, cx, cz):
        """Get or generate chunk at (cx, cz) — async, non-blocking."""
        key = (cx, cz)
        if key in self.chunks:
            return self.chunks[key]
        if key in self._generating:
            # Another coroutine is already generating this chunk, wait
            while key in self._generating:
                await asyncio.sleep(0.01)
            return self.chunks.get(key)
        self._generating.add(key)
        try:
            loop = asyncio.get_event_loop()
            chunk = await loop.run_in_executor(
                _chunk_executor, self._generate_chunk_sync, cx, cz
            )
            self.chunks[key] = chunk
            return chunk
        finally:
            self._generating.discard(key)

    def get_block(self, wx, wy, wz):
        """Get block at world coordinates."""
        if wy < 0 or wy >= CHUNK_HEIGHT:
            return 0
        cx = math.floor(wx / CHUNK_WIDTH)
        cz = math.floor(wz / CHUNK_DEPTH)
        lx = wx - cx * CHUNK_WIDTH
        lz = wz - cz * CHUNK_DEPTH
        chunk = self.get_chunk(cx, cz)
        return chunk.get_block(lx, wy, lz)

    def get_block_loaded(self, wx, wy, wz):
        """Get block only from already-loaded chunks. Returns AIR for unloaded."""
        if wy < 0 or wy >= CHUNK_HEIGHT:
            return 0
        cx = math.floor(wx / CHUNK_WIDTH)
        cz = math.floor(wz / CHUNK_DEPTH)
        key = (cx, cz)
        chunk = self.chunks.get(key)
        if chunk is None:
            return 0  # treat unloaded as air — don't block
        lx = wx - cx * CHUNK_WIDTH
        lz = wz - cz * CHUNK_DEPTH
        return chunk.get_block(lx, wy, lz)

    def set_block(self, wx, wy, wz, block_type):
        """Set block at world coordinates. Returns True if valid."""
        if wy < 0 or wy >= CHUNK_HEIGHT:
            return False
        cx = math.floor(wx / CHUNK_WIDTH)
        cz = math.floor(wz / CHUNK_DEPTH)
        lx = wx - cx * CHUNK_WIDTH
        lz = wz - cz * CHUNK_DEPTH
        chunk = self.get_chunk(cx, cz)
        chunk.set_block(lx, wy, lz, block_type)
        return True

    def get_metadata(self, wx, wy, wz):
        """Get metadata byte at world coordinates."""
        if wy < 0 or wy >= CHUNK_HEIGHT:
            return 0
        cx = math.floor(wx / CHUNK_WIDTH)
        cz = math.floor(wz / CHUNK_DEPTH)
        lx = wx - cx * CHUNK_WIDTH
        lz = wz - cz * CHUNK_DEPTH
        chunk = self.get_chunk(cx, cz)
        return chunk.get_metadata(lx, wy, lz)

    def set_metadata(self, wx, wy, wz, value):
        """Set metadata byte at world coordinates."""
        if wy < 0 or wy >= CHUNK_HEIGHT:
            return
        cx = math.floor(wx / CHUNK_WIDTH)
        cz = math.floor(wz / CHUNK_DEPTH)
        lx = wx - cx * CHUNK_WIDTH
        lz = wz - cz * CHUNK_DEPTH
        chunk = self.get_chunk(cx, cz)
        chunk.set_metadata(lx, wy, lz, value)

    def get_water_level(self, wx, wy, wz):
        """Get water level (0-7) at world coordinates."""
        return self.get_metadata(wx, wy, wz) & 0x07

    def is_water_source(self, wx, wy, wz):
        """Check if block at world coordinates is a water source."""
        return (self.get_metadata(wx, wy, wz) & 0x08) != 0

    def set_water(self, wx, wy, wz, level, is_source=False):
        """Set water at world coordinates. Level 0 removes water."""
        if level > 0:
            self.set_block(wx, wy, wz, BLOCK_WATER)
            meta = (level & 0x07) | (0x08 if is_source else 0)
            self.set_metadata(wx, wy, wz, meta)
        else:
            self.set_block(wx, wy, wz, BLOCK_AIR)
            self.set_metadata(wx, wy, wz, 0)

    def get_chunks_in_radius(self, cx, cz, radius):
        """Get all chunks within radius of (cx, cz)."""
        chunks = []
        for dx in range(-radius, radius + 1):
            for dz in range(-radius, radius + 1):
                chunks.append(self.get_chunk(cx + dx, cz + dz))
        return chunks

    def get_chunk_coords(self, x, z):
        """Convert world position to chunk coordinates."""
        return math.floor(x / CHUNK_WIDTH), math.floor(z / CHUNK_DEPTH)

    def find_spawn_y(self, wx, wz):
        """Find the Y coordinate to spawn a player at world (wx, wz)."""
        for y in range(CHUNK_HEIGHT - 1, -1, -1):
            block = self.get_block(wx, y, wz)
            if block != 0 and block != 6:  # not air and not water
                return y + 1
        return CHUNK_HEIGHT // 2
