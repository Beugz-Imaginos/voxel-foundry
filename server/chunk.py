"""Chunk: a 16x16x128 column of voxels."""

import base64
from server.config import CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT


class Chunk:
    def __init__(self, cx, cz):
        self.cx = cx
        self.cz = cz
        # Flat array: index = x + z * WIDTH + y * WIDTH * DEPTH
        self.blocks = bytearray(CHUNK_WIDTH * CHUNK_DEPTH * CHUNK_HEIGHT)
        self.metadata = bytearray(CHUNK_WIDTH * CHUNK_DEPTH * CHUNK_HEIGHT)
        # One biome byte per X/Z column. Biomes are deterministic and are
        # recomputed for legacy persisted chunks when they are loaded.
        self.biomes = bytearray(CHUNK_WIDTH * CHUNK_DEPTH)
        self.modified = False

    @staticmethod
    def _index(x, y, z):
        """Convert local 3D coordinates to flat array index."""
        return x + z * CHUNK_WIDTH + y * CHUNK_WIDTH * CHUNK_DEPTH

    def get_block(self, x, y, z):
        """Get block type at local coordinates (0-15, 0-63, 0-15)."""
        if not (0 <= x < CHUNK_WIDTH and 0 <= y < CHUNK_HEIGHT and 0 <= z < CHUNK_DEPTH):
            return 0  # air for out-of-bounds
        return self.blocks[self._index(x, y, z)]

    def set_block(self, x, y, z, block_type):
        """Set block type at local coordinates."""
        if 0 <= x < CHUNK_WIDTH and 0 <= y < CHUNK_HEIGHT and 0 <= z < CHUNK_DEPTH:
            self.blocks[self._index(x, y, z)] = block_type
            self.modified = True

    def get_metadata(self, x, y, z):
        """Get metadata byte at local coordinates."""
        if not (0 <= x < CHUNK_WIDTH and 0 <= y < CHUNK_HEIGHT and 0 <= z < CHUNK_DEPTH):
            return 0
        return self.metadata[self._index(x, y, z)]

    def set_metadata(self, x, y, z, value):
        """Set metadata byte at local coordinates."""
        if 0 <= x < CHUNK_WIDTH and 0 <= y < CHUNK_HEIGHT and 0 <= z < CHUNK_DEPTH:
            self.metadata[self._index(x, y, z)] = value
            self.modified = True

    def to_serializable(self):
        """Return dict with chunk data for network transfer."""
        return {
            "cx": self.cx,
            "cz": self.cz,
            "blocks": base64.b64encode(self.blocks).decode("ascii"),
            "metadata": base64.b64encode(self.metadata).decode("ascii"),
            "biomes": base64.b64encode(self.biomes).decode("ascii"),
        }

    @classmethod
    def from_bytes(cls, cx, cz, blocks, metadata):
        """Restore a chunk from validated raw block and metadata buffers."""
        expected = CHUNK_WIDTH * CHUNK_DEPTH * CHUNK_HEIGHT
        if len(blocks) != expected or len(metadata) != expected:
            raise ValueError("Invalid persisted chunk payload length")
        chunk = cls(cx, cz)
        chunk.blocks[:] = blocks
        chunk.metadata[:] = metadata
        chunk.modified = False
        return chunk
