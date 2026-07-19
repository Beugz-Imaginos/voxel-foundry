import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from server.config import CREATURE_MAX_PER_AREA, WOLF_SPAWN_RABBIT_THRESHOLD
from server.creature import Creature, CreatureManager


class NetworkStub:
    def __init__(self, players=None):
        self.players = players or {}
        self.events = []

    async def broadcast(self, event):
        self.events.append(event)


class SpawnWorld:
    world_time = 0.5

    @staticmethod
    def find_spawn_y(x, z):
        return 40

    @staticmethod
    def get_biome(x, z):
        return 1


class LivingEcosystemTests(unittest.TestCase):
    def test_default_predator_threshold_is_reachable(self):
        self.assertLessEqual(WOLF_SPAWN_RABBIT_THRESHOLD, CREATURE_MAX_PER_AREA)

        network = NetworkStub()
        manager = CreatureManager(SpawnWorld(), network)
        for index in range(WOLF_SPAWN_RABBIT_THRESHOLD):
            rabbit = Creature(index, 40, 0, creature_type="rabbit", biome=1)
            manager.creatures[rabbit.id] = rabbit

        # The user's local .env may deliberately disable predators. Validate
        # spawn reachability independently from that runtime preference.
        with patch("server.creature.WOLF_MAX", 2):
            asyncio.run(manager._try_spawn_wolf())

        wolves = [c for c in manager.creatures.values() if c.type == "wolf"]
        self.assertEqual(len(wolves), 1)
        self.assertEqual(network.events[0]["type"], "creature_spawn")

    def test_four_players_enrich_life_without_unbounded_growth(self):
        self.assertEqual(CreatureManager._passive_cap(1), CREATURE_MAX_PER_AREA)
        self.assertEqual(CreatureManager._passive_cap(4), CREATURE_MAX_PER_AREA + 6)
        self.assertEqual(CreatureManager._passive_cap(40), CREATURE_MAX_PER_AREA + 6)

    def test_spatial_hash_returns_only_local_matching_neighbours(self):
        manager = CreatureManager(SimpleNamespace(), NetworkStub())
        origin = Creature(0, 40, 0, creature_type="rabbit", biome=1)
        local_rabbit = Creature(5, 40, 2, creature_type="rabbit", biome=1)
        local_wolf = Creature(4, 40, 1, creature_type="wolf", biome=1)
        manager.creatures[origin.id] = origin
        manager.creatures[local_rabbit.id] = local_rabbit
        manager.creatures[local_wolf.id] = local_wolf
        for index in range(100):
            creature = Creature(100 + index * 10, 40, 100, creature_type="rabbit", biome=1)
            manager.creatures[creature.id] = creature

        manager._rebuild_spatial_index()
        neighbours = list(manager._nearby_creatures(origin, 8.0, "rabbit"))

        self.assertEqual(neighbours, [local_rabbit])

    def test_idle_network_updates_are_throttled_but_motion_stays_smooth(self):
        idle = Creature(0, 40, 0, creature_type="rabbit", biome=1)
        idle.network_elapsed = 0.0
        active = Creature(0, 40, 0, creature_type="rabbit", biome=1)
        active.network_elapsed = 0.0
        active.state = "walking"
        active.vx = 1.0

        idle_updates = sum(CreatureManager._should_sync(idle, 1 / 6) for _ in range(12))
        active_updates = sum(CreatureManager._should_sync(active, 1 / 6) for _ in range(12))

        self.assertLessEqual(idle_updates, 3)
        self.assertEqual(active_updates, 12)
        idle.state = "resting"
        self.assertTrue(CreatureManager._should_sync(idle, 0.01))

    def test_new_secret_reaches_only_the_local_matching_ecosystem(self):
        player = SimpleNamespace(id="player-1", x=0.0, y=40.0, z=0.0)
        manager = CreatureManager(SimpleNamespace(), NetworkStub({player.id: player}))
        rabbit = Creature(3, 40, 0, creature_type="rabbit", biome=1)
        wolf = Creature(5, 40, 0, creature_type="wolf", biome=1)
        guardian = Creature(7, 40, 0, creature_type="guardian", biome=1)
        wrong_biome = Creature(2, 40, 0, creature_type="rabbit", biome=2)
        distant = Creature(80, 40, 0, creature_type="rabbit", biome=1)
        for creature in (rabbit, wolf, guardian, wrong_biome, distant):
            manager.creatures[creature.id] = creature

        reactions = manager.awaken_secret(player, biome=1, radius=34.0)

        self.assertEqual(reactions, {"guardians": 1, "passive": 1, "predators": 1})
        self.assertEqual(rabbit.command, "gather")
        self.assertEqual(wolf.command, "watch")
        self.assertEqual(guardian.state, "blessing")
        self.assertIsNone(wrong_biome.command)
        self.assertIsNone(distant.command)

    def test_rabbits_rest_at_night_and_socialize_by_day(self):
        world = SimpleNamespace(world_time=0.9)
        manager = CreatureManager(world, NetworkStub())
        rabbit = Creature(0, 40, 0, creature_type="rabbit", biome=1)
        rabbit.state_timer = 0.0
        manager.creatures[rabbit.id] = rabbit

        with patch("server.creature.random.random", return_value=0.1):
            manager._update_ai(rabbit, 0.2)
        self.assertEqual(rabbit.state, "resting")

        world.world_time = 0.5
        companion = Creature(2, 40, 0, creature_type="rabbit", biome=1)
        manager.creatures[companion.id] = companion
        rabbit.state_timer = 0.0
        manager.spatial_cells = {}
        with patch("server.creature.random.random", return_value=0.1):
            manager._update_ai(rabbit, 0.2)
        self.assertEqual(rabbit.state, "socializing")
        self.assertEqual(rabbit.social_target_id, companion.id)

    def test_wolves_make_night_calls_when_the_area_is_calm(self):
        world = SimpleNamespace(world_time=0.9)
        manager = CreatureManager(world, NetworkStub())
        wolf = Creature(0, 40, 0, creature_type="wolf", biome=1)
        wolf.state_timer = 0.0
        manager.creatures[wolf.id] = wolf

        with patch("server.creature.random.random", return_value=0.1):
            asyncio.run(manager._update_wolf_ai(wolf, 0.2))

        self.assertEqual(wolf.state, "howling")
        self.assertGreater(wolf.state_timer, 0)


if __name__ == "__main__":
    unittest.main()
