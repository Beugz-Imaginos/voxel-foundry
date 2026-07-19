import unittest

import server.network as network
from server.config import BLOCK_RUNE_STONE
from server.player import Player


class DummySocket:
    def __init__(self):
        self.messages = []

    async def send_json(self, message):
        self.messages.append(message)


class DummyWorld:
    def get_block(self, x, y, z):
        return BLOCK_RUNE_STONE if (x, y, z) == (2, 40, 2) else 0

    def get_biome(self, x, z):
        return 1


class CreatureManagerStub:
    def resonate(self, player, radius):
        return {'guardians': 1, 'passive': 2, 'predators': 1}


class RelicRewardTests(unittest.IsolatedAsyncioTestCase):
    async def test_site_is_rewarded_only_once_per_player_and_chunk(self):
        previous_world = network.world
        try:
            network.world = DummyWorld()
            socket = DummySocket()
            player = Player('player-1', 'Exploratrice', socket)
            player.x, player.y, player.z = 2.0, 39.0, 2.0
            payload = {'x': 2, 'y': 40, 'z': 2}

            await network.handle_relic_inspect(player, payload)
            await network.handle_relic_inspect(player, payload)

            self.assertEqual(player.relic_fragments, 1)
            self.assertEqual(len(player.discovered_relic_sites), 1)
            self.assertTrue(socket.messages[0]['awarded'])
            self.assertFalse(socket.messages[1]['awarded'])
            self.assertEqual(socket.messages[1]['count'], 1)
        finally:
            network.world = previous_world

    async def test_unlocked_pulse_is_broadcast_then_enforces_cooldown(self):
        previous_world = network.world
        previous_players = network.players
        previous_creatures = network.creature_manager
        try:
            network.world = DummyWorld()
            network.creature_manager = CreatureManagerStub()
            network.players = {}
            socket = DummySocket()
            player = Player('player-1', 'Exploratrice', socket)
            player.x, player.y, player.z = 2.0, 39.0, 2.0
            player.relic_fragments = 1
            network.players[player.id] = player

            await network.handle_relic_pulse(player)
            await network.handle_relic_pulse(player)

            self.assertEqual(socket.messages[0]['type'], 'arcane_pulse')
            self.assertEqual(socket.messages[0]['reactions']['passive'], 2)
            self.assertTrue(socket.messages[1]['accepted'])
            self.assertEqual(socket.messages[1]['cooldown'], network.RELIC_PULSE_COOLDOWN)
            self.assertFalse(socket.messages[2]['accepted'])
            self.assertEqual(socket.messages[2]['reason'], 'cooldown')
            self.assertGreater(socket.messages[2]['remaining'], 0)
        finally:
            network.world = previous_world
            network.players = previous_players
            network.creature_manager = previous_creatures

    async def test_pulse_remains_locked_without_a_discovered_site(self):
        socket = DummySocket()
        player = Player('player-1', 'Exploratrice', socket)

        await network.handle_relic_pulse(player)

        self.assertFalse(socket.messages[0]['accepted'])
        self.assertEqual(socket.messages[0]['reason'], 'locked')


if __name__ == '__main__':
    unittest.main()
