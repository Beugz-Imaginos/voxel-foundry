import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import server.network as network
from server.config import BLOCK_GRASS
from server.player import Player
from server.world_events import WorldEventManager


class Clock:
    def __init__(self, value=100.0):
        self.value = value

    def __call__(self):
        return self.value


class PredictableRandom:
    @staticmethod
    def random():
        return 0.0

    @staticmethod
    def uniform(low, high):
        return low


class EventWorld:
    world_time = 0.5

    @staticmethod
    def find_spawn_y(x, z):
        return 40

    @staticmethod
    def get_block(x, y, z):
        return BLOCK_GRASS

    @staticmethod
    def get_biome(x, z):
        return 1


class EventNetwork:
    def __init__(self, players=None):
        self.players = players or {}
        self.broadcasts = []
        self.direct = []

    async def broadcast(self, payload):
        self.broadcasts.append(payload)

    async def send_to(self, player, payload):
        self.direct.append((player.id, payload))


def make_player(index, x=0.0, z=0.0):
    return SimpleNamespace(
        id=f"player-{index}",
        name=f"Explorateur {index}",
        x=x,
        y=40.0,
        z=z,
        hp=50,
        max_hp=100,
        is_bot=False,
        is_dead=False,
        world_echoes=0,
        resolved_world_events=set(),
    )


class WorldEventManagerTests(unittest.TestCase):
    def test_active_budget_is_strict_for_four_players(self):
        self.assertEqual(WorldEventManager.active_cap(1), 1)
        self.assertEqual(WorldEventManager.active_cap(2), 1)
        self.assertEqual(WorldEventManager.active_cap(3), 2)
        self.assertEqual(WorldEventManager.active_cap(4), 2)
        self.assertEqual(WorldEventManager.active_cap(40), 2)

    def test_first_event_spawns_after_a_short_discovery_delay(self):
        clock = Clock()
        player = make_player(0)
        event_network = EventNetwork({player.id: player})
        manager = WorldEventManager(EventWorld(), event_network, clock=clock, rng=PredictableRandom())

        with patch("server.world_events.WORLD_EVENTS_ENABLED", True):
            asyncio.run(manager.tick())
            self.assertEqual(manager.next_spawn_at, 110.0)
            clock.value = 111.0
            asyncio.run(manager.tick())

        self.assertEqual(len(manager.active), 1)
        event = next(iter(manager.active.values()))
        self.assertEqual(event.biome, 1)
        self.assertEqual(event.title, "Migration des Lucioles-racines")
        self.assertEqual(event_network.broadcasts[0]["type"], "world_event_spawn")

    def test_four_players_receive_two_fairly_distributed_encounters(self):
        clock = Clock()
        players = [make_player(index, x=index * 200.0) for index in range(4)]
        event_network = EventNetwork({player.id: player for player in players})
        manager = WorldEventManager(EventWorld(), event_network, clock=clock, rng=PredictableRandom())
        manager.next_spawn_at = 0.0

        with patch("server.world_events.WORLD_EVENTS_ENABLED", True):
            asyncio.run(manager.tick())
            clock.value = manager.next_spawn_at + 0.1
            asyncio.run(manager.tick())

        self.assertEqual(len(manager.active), 2)
        event_x = sorted(round(event.x, 1) for event in manager.active.values())
        self.assertEqual(event_x, [20.5, 220.5])
        self.assertEqual(set(manager.last_targeted), {players[0].id, players[1].id})

    def test_resolution_rewards_every_nearby_explorer_once(self):
        clock = Clock()
        resolver = make_player(0)
        companion = make_player(1, x=4.0)
        distant = make_player(2, x=200.0)
        players = {player.id: player for player in (resolver, companion, distant)}
        event_network = EventNetwork(players)
        manager = WorldEventManager(EventWorld(), event_network, clock=clock, rng=PredictableRandom())
        manager.next_spawn_at = 0.0
        with patch("server.world_events.WORLD_EVENTS_ENABLED", True):
            asyncio.run(manager.tick())
        event = next(iter(manager.active.values()))
        resolver.x, resolver.z = event.x, event.z
        companion.x, companion.z = event.x + 3.0, event.z

        result = asyncio.run(manager.resolve_near(resolver, radius=15.0))

        self.assertEqual(result["participants"], 2)
        self.assertFalse(manager.active)
        self.assertEqual((resolver.world_echoes, companion.world_echoes, distant.world_echoes), (1, 1, 0))
        self.assertEqual((resolver.hp, companion.hp, distant.hp), (58, 58, 50))
        rewards = [payload for _, payload in event_network.direct if payload["type"] == "world_event_reward"]
        self.assertEqual(len(rewards), 2)
        self.assertEqual(event_network.broadcasts[-1]["type"], "world_event_resolved")

    def test_expiration_removes_event_without_reward(self):
        clock = Clock()
        player = make_player(0)
        event_network = EventNetwork({player.id: player})
        manager = WorldEventManager(EventWorld(), event_network, clock=clock, rng=PredictableRandom())
        manager.next_spawn_at = 0.0
        with patch("server.world_events.WORLD_EVENTS_ENABLED", True):
            asyncio.run(manager.tick())
            event = next(iter(manager.active.values()))
            manager.next_spawn_at = event.expires_at + 1000
            clock.value = event.expires_at + 0.1
            asyncio.run(manager.tick())

        self.assertFalse(manager.active)
        self.assertEqual(event_network.broadcasts[-1], {
            "type": "world_event_end", "id": event.id, "reason": "expired",
        })
        self.assertEqual(player.world_echoes, 0)

    def test_join_snapshot_contains_only_active_events(self):
        clock = Clock()
        player = make_player(0)
        event_network = EventNetwork({player.id: player})
        manager = WorldEventManager(EventWorld(), event_network, clock=clock, rng=PredictableRandom())
        manager.next_spawn_at = 0.0
        with patch("server.world_events.WORLD_EVENTS_ENABLED", True):
            asyncio.run(manager.tick())
        asyncio.run(manager.send_state_to(player))

        _, payload = event_network.direct[-1]
        self.assertEqual(payload["type"], "world_event_snapshot")
        self.assertEqual(len(payload["events"]), 1)
        self.assertGreater(payload["events"][0]["remaining"], 0)


class DummySocket:
    def __init__(self):
        self.messages = []

    async def send_json(self, payload):
        self.messages.append(payload)


class PulseEventStub:
    def __init__(self):
        self.calls = []

    async def resolve_near(self, player, radius):
        self.calls.append((player.id, radius))
        return {"id": "event-1", "title": "Danse des Braises", "participants": 4}


class WorldEventPulseIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_arcane_pulse_resolves_nearby_world_event(self):
        previous = (
            network.world,
            network.world_event_manager,
            network.creature_manager,
            dict(network.players),
        )
        try:
            network.world = EventWorld()
            manager = PulseEventStub()
            network.world_event_manager = manager
            network.creature_manager = None
            network.players.clear()
            socket = DummySocket()
            player = Player("player-1", "Exploratrice", socket)
            player.x, player.y, player.z = 0.0, 40.0, 0.0
            player.relic_fragments = 1
            network.players[player.id] = player

            await network.handle_relic_pulse(player)

            self.assertEqual(manager.calls, [(player.id, 15.0)])
            result = next(message for message in socket.messages if message["type"] == "relic_pulse_result")
            self.assertEqual(result["world_event"]["participants"], 4)
        finally:
            network.world, network.world_event_manager, network.creature_manager, saved_players = previous
            network.players.clear()
            network.players.update(saved_players)


if __name__ == "__main__":
    unittest.main()
