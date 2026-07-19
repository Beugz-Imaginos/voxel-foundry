import os
import tempfile
import unittest

from server.chunk import Chunk
from server.storage import WorldStorage


class StorageTests(unittest.TestCase):
    def test_chunk_and_world_seed_survive_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "world.sqlite3")
            storage = WorldStorage(path)
            self.assertEqual(storage.initialize_world(4242), 4242)
            chunk = Chunk(-2, 3)
            chunk.set_block(4, 20, 5, 10)
            chunk.set_metadata(4, 20, 5, 7)
            self.assertEqual(storage.save_chunks([chunk]), 1)
            snapshot = storage.snapshot("test")
            storage.close()

            reopened = WorldStorage(path)
            loaded = reopened.load_chunk(-2, 3)
            self.assertEqual(reopened.initialize_world(7), 4242)
            self.assertEqual(loaded.get_block(4, 20, 5), 10)
            self.assertEqual(loaded.get_metadata(4, 20, 5), 7)
            reopened.close()
            self.assertTrue(os.path.exists(snapshot))
