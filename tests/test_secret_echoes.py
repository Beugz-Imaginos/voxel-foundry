import unittest

import server.network as network
from server.config import BLOCK_RUNE_STONE
from server.player import Player


class DummySocket:
    def __init__(self):
        self.messages = []

    async def send_json(self, message):
        self.messages.append(message)


class SecretWorld:
    def __init__(self, biome=1, world_time=0.5):
        self.biome = biome
        self.world_time = world_time

    def get_block(self, x, y, z):
        relics = {(2, 40, 2), (3, 40, 2), (2, 41, 2), (2, 40, 3)}
        return BLOCK_RUNE_STONE if (x, y, z) in relics else 0

    get_block_loaded = get_block

    def get_biome(self, x, z):
        return self.biome


class SecretEchoTests(unittest.IsolatedAsyncioTestCase):
    def test_each_biome_has_a_reachable_and_generous_time_window(self):
        inside = {0: 0.25, 1: 0.50, 2: 0.75, 3: 0.90, 4: 0.50}
        outside = {0: 0.50, 1: 0.70, 2: 0.50, 3: 0.50, 4: 0.75}
        for biome in range(5):
            secret, ready = network._secret_echo_status(biome, inside[biome])
            self.assertIsNotNone(secret)
            self.assertTrue(ready)
            self.assertFalse(network._secret_echo_status(biome, outside[biome])[1])

    async def test_secret_is_awakened_once_and_increases_max_health(self):
        previous_world = network.world
        try:
            network.world = SecretWorld(biome=1, world_time=0.5)
            socket = DummySocket()
            player = Player("player-1", "Exploratrice", socket)
            player.x, player.y, player.z = 2.0, 39.0, 2.0
            payload = {"x": 2, "y": 40, "z": 2}

            await network.handle_relic_inspect(player, payload)
            await network.handle_relic_inspect(player, payload)

            first, second = socket.messages
            self.assertTrue(first["secret"]["awakened"])
            self.assertEqual(first["secret"]["count"], 1)
            self.assertEqual(first["max_hp"], 105)
            self.assertFalse(second["secret"]["awakened"])
            self.assertTrue(second["secret"]["unlocked"])
            self.assertEqual(player.secret_echoes, 1)
            self.assertEqual(player.max_hp, 105)
        finally:
            network.world = previous_world

    async def test_four_players_keep_independent_secret_progress(self):
        previous_world = network.world
        try:
            network.world = SecretWorld(biome=1, world_time=0.5)
            players = []
            for index in range(4):
                socket = DummySocket()
                player = Player(f"player-{index}", f"Explorateur {index}", socket)
                player.x, player.y, player.z = 2.0, 39.0, 2.0
                await network.handle_relic_inspect(player, {"x": 2, "y": 40, "z": 2})
                players.append(player)

            self.assertEqual([player.secret_echoes for player in players], [1, 1, 1, 1])
            self.assertEqual([player.max_hp for player in players], [105, 105, 105, 105])
        finally:
            network.world = previous_world

    async def test_dormant_secret_returns_a_clue_without_reward(self):
        previous_world = network.world
        try:
            network.world = SecretWorld(biome=1, world_time=0.2)
            socket = DummySocket()
            player = Player("player-1", "Exploratrice", socket)
            player.x, player.y, player.z = 2.0, 39.0, 2.0

            await network.handle_relic_inspect(player, {"x": 2, "y": 40, "z": 2})

            secret = socket.messages[0]["secret"]
            self.assertFalse(secret["ready"])
            self.assertFalse(secret["awakened"])
            self.assertTrue(secret["eligible"])
            self.assertIn("Brume", secret["hint"])
            self.assertEqual(player.max_hp, 100)
        finally:
            network.world = previous_world


if __name__ == "__main__":
    unittest.main()
