import asyncio
import os
import tempfile
import unittest

from server.build_queue import BuildQueue
from server.storage import WorldStorage


class FakePlayer:
    id = "player-1"
    name = "Architecte"


class FakeWorld:
    def __init__(self):
        self.blocks = {}
        self.metadata = {}

    def get_block(self, x, y, z):
        return self.blocks.get((x, y, z), 0)

    def set_block(self, x, y, z, value):
        self.blocks[(x, y, z)] = value

    def get_metadata(self, x, y, z):
        return self.metadata.get((x, y, z), 0)

    def set_metadata(self, x, y, z, value):
        self.metadata[(x, y, z)] = value


class MountainWorld(FakeWorld):
    def get_biome(self, x, z):
        return 3


class FakeNetwork:
    def __init__(self):
        self.events = []

    async def broadcast(self, payload, exclude=None):
        self.events.append(payload)

    async def send_to(self, player, payload):
        self.events.append(payload)


async def wait_for_status(job, status, timeout=2):
    async with asyncio.timeout(timeout):
        while job.status != status:
            await asyncio.sleep(0.01)


class BuildQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_exposes_biome_architecture_metadata(self):
        world = MountainWorld()
        network = FakeNetwork()
        queue = BuildQueue(world, None, network)
        player = FakePlayer()
        await queue.start()
        try:
            job = await queue.request(player, "sanctuaire de cristal", (4, 22, 9))
            await wait_for_status(job, "preview")
            self.assertEqual(job.archetype, "sanctuary")
            self.assertEqual(job.design_title, "Autel du Ciel Gelé")
            self.assertEqual(job.biome_name, "Cimes de Verre")
            preview = next(event for event in network.events if event.get("type") == "bot_preview")
            self.assertEqual(preview["design_title"], job.design_title)
            self.assertEqual(preview["biome_name"], job.biome_name)
        finally:
            await queue.stop()

    async def test_preview_confirm_and_conflict_safe_undo(self):
        world = FakeWorld()
        network = FakeNetwork()
        queue = BuildQueue(world, None, network)
        player = FakePlayer()
        await queue.start()
        try:
            job = await queue.request(player, "tour runique", (10, 20, 10))
            await wait_for_status(job, "preview")
            self.assertGreater(len(job.blocks), 100)
            await queue.decide(player, job.id, "confirm")
            await wait_for_status(job, "completed")

            preview_clear = next(
                event for event in network.events
                if event.get("type") == "bot_preview_clear" and event.get("job_id") == job.id
            )
            self.assertEqual(preview_clear.get("reason"), "confirm")

            changed = job.changes[0]
            x, y, z, old_type, old_meta, placed_type = changed
            world.set_block(x, y, z, 14)  # a later human edit must be preserved
            await queue.undo(player)
            self.assertEqual(job.status, "undone")
            self.assertEqual(world.get_block(x, y, z), 14)
            self.assertTrue(any(e.get("type") == "block_updates_batch" for e in network.events))
        finally:
            await queue.stop()

    async def test_progress_reaches_total_when_plan_is_already_present(self):
        world = FakeWorld()
        network = FakeNetwork()
        queue = BuildQueue(world, None, network)
        player = FakePlayer()
        await queue.start()
        try:
            job = await queue.request(player, "tour déjà matérialisée", (2, 18, 2))
            await wait_for_status(job, "preview")
            for x, y, z, block_type in job.blocks:
                world.set_block(x, y, z, block_type)
                world.set_metadata(x, y, z, 0)

            await queue.decide(player, job.id, "confirm")
            await wait_for_status(job, "completed")

            progress = [
                event for event in network.events
                if event.get("type") == "bot_job_progress" and event.get("job_id") == job.id
            ]
            self.assertTrue(progress)
            self.assertEqual(progress[-1]["placed"], len(job.blocks))
            self.assertEqual(progress[-1]["total"], len(job.blocks))
            self.assertEqual(job.changes, [])
        finally:
            await queue.stop()

    async def test_undo_history_survives_restart_for_same_name(self):
        with tempfile.TemporaryDirectory() as folder:
            storage = WorldStorage(os.path.join(folder, "world.sqlite3"))
            world = FakeWorld()
            network = FakeNetwork()
            queue = BuildQueue(world, storage, network)
            player = FakePlayer()
            await queue.start()
            job = await queue.request(player, "sanctuaire", (0, 12, 0))
            await wait_for_status(job, "preview")
            await queue.decide(player, job.id, "confirm")
            await wait_for_status(job, "completed")
            await queue.stop()

            restarted = BuildQueue(world, storage, network)
            await restarted.start()
            try:
                reconnecting_player = type("Player", (), {"id": "new-session", "name": "Architecte"})()
                await restarted.undo(reconnecting_player)
                self.assertEqual(restarted.jobs[job.id].status, "undone")
            finally:
                await restarted.stop()
                storage.close()
