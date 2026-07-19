import unittest

from server.bot import BotCompanion
from server.terrain import BIOME_DESERT


class FakeWorld:
    def get_biome(self, x, z):
        return BIOME_DESERT


class FakeNetwork:
    def __init__(self):
        self.events = []

    async def broadcast(self, payload, exclude=None):
        self.events.append(payload)


class OfflineBrain:
    def __init__(self):
        self.prompts = []

    async def generate_creative_blocks(self, prompt):
        self.prompts.append(prompt)
        return None


class BotBuildContentTests(unittest.IsolatedAsyncioTestCase):
    async def test_offline_creative_build_uses_local_biome_library(self):
        network = FakeNetwork()
        companion = BotCompanion(FakeWorld(), network)
        offline_brain = OfflineBrain()
        companion.brain = offline_brain

        await companion._creative_build_background("un grand arbre", 12, 40, 9)

        self.assertTrue(companion.builder.is_building())
        self.assertEqual(companion.builder.plan_description, "Palmier des Astres")
        self.assertIn("Dunes Solaires", offline_brain.prompts[0])
        self.assertTrue(all(y >= 40 for _, y, _, _ in companion.builder.active_plan))
        chat_messages = [event["message"] for event in network.events if event.get("type") == "chat_message"]
        self.assertTrue(any("Palmier des Astres" in message for message in chat_messages))


if __name__ == "__main__":
    unittest.main()
