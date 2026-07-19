import struct
import unittest
import zlib

from server.chunk import Chunk
from server.network import send_chunk_binary


class FakeSocket:
    def __init__(self):
        self.payload = None

    async def send_bytes(self, payload):
        self.payload = payload


class FakePlayer:
    def __init__(self):
        self.ws = FakeSocket()


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_vfc2_chunk_frame_round_trip(self):
        chunk = Chunk(-4, 9)
        chunk.set_block(2, 30, 3, 15)
        player = FakePlayer()
        await send_chunk_binary(player, chunk)

        magic, cx, cz, checksum = struct.unpack("<4siiI", player.ws.payload[:16])
        raw = zlib.decompress(player.ws.payload[16:])
        self.assertEqual((magic, cx, cz), (b"VFC2", -4, 9))
        self.assertEqual(zlib.crc32(raw), checksum)
        self.assertEqual(len(raw), len(chunk.blocks) + len(chunk.metadata) + len(chunk.biomes))
