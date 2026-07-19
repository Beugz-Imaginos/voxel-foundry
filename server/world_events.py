"""Lightweight, server-authoritative biome encounters for cooperative exploration."""

from dataclasses import dataclass
import math
import random
import time
import uuid

from server.config import (
    BLOCK_AIR,
    BLOCK_WATER,
    CHUNK_HEIGHT,
    WORLD_EVENTS_ENABLED,
    WORLD_EVENT_DURATION,
    WORLD_EVENT_INTERVAL_MIN,
    WORLD_EVENT_INTERVAL_MAX,
)


EVENT_PROFILES = {
    0: {
        "kind": "dawn_procession",
        "title": "Procession de l’Aube",
        "hint": "Des veilleuses solaires dérivent au ras des herbes. Suivez leur cercle et répondez par une impulsion.",
        "resolved": "Les veilleuses dessinent un ancien chemin avant de rejoindre le ciel.",
    },
    1: {
        "kind": "root_migration",
        "title": "Migration des Lucioles-racines",
        "hint": "Une nuée remonte des racines. Approchez sans la disperser, puis faites résonner la Forge.",
        "resolved": "La nuée révèle un battement enfoui sous la canopée.",
    },
    2: {
        "kind": "zephyr_ribbon",
        "title": "Ruban du Zéphyr",
        "hint": "Un courant violet s’est noué entre les pierres. Rejoignez son œil et lancez une impulsion.",
        "resolved": "Le ruban libère une note qui voyage vers les îles célestes.",
    },
    3: {
        "kind": "frost_bloom",
        "title": "Éclosion de Givre",
        "hint": "Des éclats froids fleurissent sans orage. Leur cœur attend une impulsion arcanique.",
        "resolved": "Le givre se change en constellation et mémorise votre passage.",
    },
    4: {
        "kind": "ember_dance",
        "title": "Danse des Braises",
        "hint": "Des braises tournent contre le vent. Entrez dans leur danse et réveillez-les avec la Forge.",
        "resolved": "Les braises tracent un fragment de la cité ensevelie.",
    },
}


@dataclass
class WorldEvent:
    id: str
    kind: str
    title: str
    hint: str
    resolved_text: str
    biome: int
    x: float
    y: float
    z: float
    created_at: float
    expires_at: float

    def to_dict(self, now=None):
        current = time.monotonic() if now is None else now
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "hint": self.hint,
            "biome": self.biome,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "z": round(self.z, 2),
            "remaining": round(max(0.0, self.expires_at - current), 1),
        }


class WorldEventManager:
    """Keeps at most two rare encounters active, regardless of player count."""

    def __init__(self, world, network_module, clock=time.monotonic, rng=None):
        self.world = world
        self.network = network_module
        self.clock = clock
        self.rng = rng or random.Random()
        self.active = {}
        self.next_spawn_at = None
        self.last_targeted = {}

    @staticmethod
    def active_cap(player_count):
        """One encounter for a small party, two for three or more explorers."""
        return max(1, min(2, (max(1, int(player_count)) + 1) // 2))

    def _players(self):
        return [
            player for player in self.network.players.values()
            if not getattr(player, "is_bot", False) and not getattr(player, "is_dead", False)
        ]

    async def tick(self):
        """Expire old events and occasionally create one near an active explorer."""
        if not WORLD_EVENTS_ENABLED:
            return
        now = self.clock()
        for event in list(self.active.values()):
            if event.expires_at > now:
                continue
            self.active.pop(event.id, None)
            await self.network.broadcast({
                "type": "world_event_end",
                "id": event.id,
                "reason": "expired",
            })

        players = self._players()
        if not players:
            self.next_spawn_at = None
            return
        if self.next_spawn_at is None:
            self.next_spawn_at = now + 10.0
            return
        if now < self.next_spawn_at or len(self.active) >= self.active_cap(len(players)):
            return

        spawned = await self._spawn(players, now)
        delay_min = max(18.0, min(WORLD_EVENT_INTERVAL_MIN, WORLD_EVENT_INTERVAL_MAX))
        delay_max = max(delay_min, max(WORLD_EVENT_INTERVAL_MIN, WORLD_EVENT_INTERVAL_MAX))
        self.next_spawn_at = now + (self.rng.uniform(delay_min, delay_max) if spawned else 12.0)

    async def _spawn(self, players, now):
        target = min(players, key=lambda player: self.last_targeted.get(player.id, -math.inf))
        for _ in range(8):
            angle = self.rng.random() * math.tau
            distance = self.rng.uniform(20.0, 34.0)
            x = int(round(target.x + math.cos(angle) * distance))
            z = int(round(target.z + math.sin(angle) * distance))
            y = int(self.world.find_spawn_y(x, z))
            if y <= 1 or y >= CHUNK_HEIGHT - 3:
                continue
            surface = self.world.get_block(x, y - 1, z)
            if surface in (BLOCK_AIR, BLOCK_WATER):
                continue
            if any((event.x - x) ** 2 + (event.z - z) ** 2 < 52 ** 2 for event in self.active.values()):
                continue
            biome = int(self.world.get_biome(x, z))
            profile = EVENT_PROFILES.get(biome, EVENT_PROFILES[0])
            event = WorldEvent(
                id=str(uuid.uuid4())[:8],
                kind=profile["kind"],
                title=profile["title"],
                hint=profile["hint"],
                resolved_text=profile["resolved"],
                biome=biome,
                x=x + 0.5,
                y=y + 0.15,
                z=z + 0.5,
                created_at=now,
                expires_at=now + max(35.0, WORLD_EVENT_DURATION),
            )
            self.active[event.id] = event
            self.last_targeted[target.id] = now
            await self.network.broadcast({"type": "world_event_spawn", **event.to_dict(now)})
            return event
        return None

    async def send_state_to(self, player):
        now = self.clock()
        await self.network.send_to(player, {
            "type": "world_event_snapshot",
            "events": [event.to_dict(now) for event in self.active.values() if event.expires_at > now],
        })

    async def resolve_near(self, resolver, radius=15.0):
        """Resolve the closest event and reward every nearby living explorer."""
        radius_sq = radius * radius
        candidates = []
        for event in self.active.values():
            dx = event.x - resolver.x
            dy = event.y - resolver.y
            dz = event.z - resolver.z
            distance_sq = dx * dx + dz * dz
            if distance_sq <= radius_sq and abs(dy) <= 18.0:
                candidates.append((distance_sq, event))
        if not candidates:
            return None

        _, event = min(candidates, key=lambda item: item[0])
        self.active.pop(event.id, None)
        participants = []
        for player in self._players():
            distance_sq = (player.x - event.x) ** 2 + (player.z - event.z) ** 2
            if distance_sq > 32.0 ** 2 or abs(player.y - event.y) > 22.0:
                continue
            if event.id in player.resolved_world_events:
                continue
            player.resolved_world_events.add(event.id)
            player.world_echoes += 1
            player.hp = min(player.max_hp, player.hp + 8)
            participants.append(player)
            await self.network.send_to(player, {
                "type": "world_event_reward",
                "id": event.id,
                "count": player.world_echoes,
                "hp": player.hp,
                "max_hp": player.max_hp,
            })

        payload = {
            "type": "world_event_resolved",
            **event.to_dict(self.clock()),
            "resolver_id": resolver.id,
            "resolver_name": resolver.name,
            "resolved_text": event.resolved_text,
            "participants": len(participants),
        }
        await self.network.broadcast(payload)
        return {
            "id": event.id,
            "title": event.title,
            "biome": event.biome,
            "participants": len(participants),
        }
