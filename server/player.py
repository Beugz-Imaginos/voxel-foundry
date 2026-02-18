"""Player: represents a connected player."""

import math
from server.config import CHUNK_WIDTH, CHUNK_DEPTH, PLAYER_MAX_HP


class Player:
    def __init__(self, player_id, name, ws):
        self.id = player_id
        self.name = name
        self.ws = ws
        self.is_bot = False
        self.x = 0.0
        self.y = 30.0
        self.z = 0.0
        self.yaw = 0.0
        self.pitch = 0.0
        self.loaded_chunks = set()  # (cx, cz) tuples

        # HP system
        self.hp = PLAYER_MAX_HP
        self.max_hp = PLAYER_MAX_HP
        self.is_dead = False
        self.respawn_timer = 0.0

        # Player mode: 'creation' or 'portal'
        self.mode = 'creation'

        # Previous position for portal traversal detection
        self.prev_x = self.x
        self.prev_y = self.y
        self.prev_z = self.z

        # Velocity from client (for teleportation preservation)
        self.vx = 0.0
        self.vy = 0.0
        self.vz = 0.0

    def get_chunk_pos(self):
        """Return chunk coordinates the player is standing in."""
        return (
            math.floor(self.x / CHUNK_WIDTH),
            math.floor(self.z / CHUNK_DEPTH),
        )

    def to_dict(self):
        """Serializable player state for network messages."""
        return {
            "id": self.id,
            "name": self.name,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "yaw": self.yaw,
            "pitch": self.pitch,
        }
