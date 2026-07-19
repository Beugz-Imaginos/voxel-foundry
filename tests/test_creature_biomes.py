import asyncio
import unittest
from types import SimpleNamespace

from server.creature import Creature, CreatureManager
from server.world import World


class CreatureBiomeTests(unittest.TestCase):
    def test_creature_payload_preserves_biome_and_visible_state(self):
        for biome in range(5):
            with self.subTest(biome=biome):
                creature = Creature(2, 40, 3, creature_type='rabbit', biome=biome)
                creature.state = 'fleeing'
                payload = creature.to_dict()
                self.assertEqual(payload['biome'], biome)
                self.assertEqual(payload['state'], 'fleeing')
                spawn_payload = creature.to_spawn_dict()
                self.assertEqual(spawn_payload['creature_type'], 'rabbit')
                self.assertNotIn('type', spawn_payload)

    def test_world_biome_matches_generated_chunk_column(self):
        world = World(42)
        for wx, wz in ((8, 8), (-41, 19), (320, -217), (740, 508)):
            with self.subTest(wx=wx, wz=wz):
                cx, cz = world.get_chunk_coords(wx, wz)
                chunk = world.get_chunk(cx, cz)
                lx = wx - cx * 16
                lz = wz - cz * 16
                self.assertEqual(world.get_biome(wx, wz), chunk.biomes[lx + lz * 16])

    def test_nearby_passive_creature_forms_temporary_follow_link(self):
        manager = CreatureManager(SimpleNamespace(), SimpleNamespace())
        player = SimpleNamespace(id='player-1', x=1.0, y=40.0, z=1.0)
        rabbit = Creature(2.0, 40.0, 2.0, creature_type='rabbit', biome=1)
        manager.creatures[rabbit.id] = rabbit

        response = manager.interact(player, rabbit.id)

        self.assertTrue(response['accepted'])
        self.assertEqual(response['name'], 'Lièvre-mousse')
        self.assertEqual(rabbit.command, 'follow')
        self.assertEqual(rabbit.command_target, player.id)
        self.assertGreater(rabbit.command_timer, 10)

    def test_hunting_wolf_refuses_interaction(self):
        manager = CreatureManager(SimpleNamespace(), SimpleNamespace())
        player = SimpleNamespace(id='player-1', x=1.0, y=40.0, z=1.0)
        wolf = Creature(2.0, 40.0, 2.0, creature_type='wolf', biome=3)
        wolf.state = 'hunting'
        manager.creatures[wolf.id] = wolf

        response = manager.interact(player, wolf.id)

        self.assertFalse(response['accepted'])
        self.assertEqual(response['name'], 'Loup de cristal')
        self.assertIsNone(wolf.command)

    def test_guardian_offers_a_blessing_without_leaving_its_site(self):
        manager = CreatureManager(SimpleNamespace(), SimpleNamespace())
        player = SimpleNamespace(id='player-1', x=1.0, y=40.0, z=1.0)
        guardian = Creature(2.0, 40.0, 2.0, creature_type='guardian', biome=4)
        manager.creatures[guardian.id] = guardian

        response = manager.interact(player, guardian.id)

        self.assertTrue(response['accepted'])
        self.assertEqual(response['name'], 'Gardien solaire')
        self.assertEqual(guardian.state, 'blessing')
        self.assertIsNone(guardian.command)
        self.assertGreater(guardian.state_timer, 0)

    def test_major_landmark_awakens_a_guardian(self):
        world = World(42)

        class NetworkStub:
            def __init__(self):
                self.events = []
                self.players = {}

            async def broadcast(self, event):
                self.events.append(event)

        network = NetworkStub()
        player = SimpleNamespace(
            id='player-1', x=-8.0, y=40.0, z=8.0,
            is_bot=False, is_dead=False,
            get_chunk_pos=lambda: (-1, 0),
        )
        network.players[player.id] = player
        manager = CreatureManager(world, network)

        asyncio.run(manager._try_spawn_guardian(network.players))

        guardians = [creature for creature in manager.creatures.values() if creature.type == 'guardian']
        self.assertEqual(len(guardians), 1)
        self.assertEqual(guardians[0].home_chunk, (-1, 0))
        self.assertEqual(network.events[0]['type'], 'creature_spawn')

    def test_relic_pulse_blesses_attracts_and_repels_wildlife(self):
        player = SimpleNamespace(id='player-1', x=0.0, y=40.0, z=0.0)
        network = SimpleNamespace(players={player.id: player})
        manager = CreatureManager(SimpleNamespace(), network)
        rabbit = Creature(3.0, 40.0, 0.0, creature_type='rabbit', biome=1)
        wolf = Creature(4.0, 40.0, 0.0, creature_type='wolf', biome=1)
        guardian = Creature(5.0, 40.0, 0.0, creature_type='guardian', biome=1)
        for creature in (rabbit, wolf, guardian):
            manager.creatures[creature.id] = creature

        reactions = manager.resonate(player, 10.0)

        self.assertEqual(reactions, {'guardians': 1, 'passive': 1, 'predators': 1})
        self.assertEqual(rabbit.command, 'follow')
        self.assertEqual(rabbit.command_target, player.id)
        self.assertEqual(wolf.command, 'scatter')
        self.assertEqual(wolf.state, 'fleeing')
        self.assertEqual(guardian.state, 'blessing')
        self.assertGreaterEqual(guardian.state_timer, 6.0)


if __name__ == '__main__':
    unittest.main()
