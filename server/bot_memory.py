"""Session memory for the bot companion.
Stores conversation history, events, and build state.
All data is lost on server restart."""

import time
from collections import deque
from server.config import BOT_MEMORY_MAX_MESSAGES, BOT_MEMORY_MAX_EVENTS


class BotMemory:
    def __init__(self):
        self.chat_history = deque(maxlen=BOT_MEMORY_MAX_MESSAGES)
        self.events = deque(maxlen=BOT_MEMORY_MAX_EVENTS)
        self.known_players = {}  # id -> name
        self.buildings_built = []
        self.current_task = None

    def add_chat(self, speaker, message):
        self.chat_history.append({
            "time": time.time(),
            "speaker": speaker,
            "message": message,
        })

    def add_event(self, description):
        self.events.append({
            "time": time.time(),
            "description": description,
        })

    def register_player(self, player_id, name):
        self.known_players[player_id] = name

    def unregister_player(self, player_id):
        self.known_players.pop(player_id, None)

    def record_build(self, description, x=None, y=None, z=None):
        entry = {"description": description}
        if x is not None:
            entry["x"] = int(x)
            entry["y"] = int(y)
            entry["z"] = int(z)
        self.buildings_built.append(entry)

    def get_context_string(self):
        """Build a context string for the LLM prompt."""
        lines = []

        player_names = list(self.known_players.values())
        if player_names:
            lines.append(f"Joueurs connectes: {', '.join(player_names)}")

        recent_chat = list(self.chat_history)[-10:]
        if recent_chat:
            lines.append("Chat recent:")
            for entry in recent_chat:
                lines.append(f"  {entry['speaker']}: {entry['message']}")

        recent_events = list(self.events)[-5:]
        if recent_events:
            lines.append("Evenements recents:")
            for event in recent_events:
                lines.append(f"  - {event['description']}")

        if self.current_task:
            lines.append(f"Tache actuelle: {self.current_task}")

        if self.buildings_built:
            build_strs = []
            for b in self.buildings_built[-5:]:
                if isinstance(b, dict):
                    desc = b["description"]
                    if "x" in b:
                        build_strs.append(f"{desc} a ({b['x']},{b['y']},{b['z']})")
                    else:
                        build_strs.append(desc)
                else:
                    build_strs.append(str(b))
            lines.append(f"Constructions realisees: {', '.join(build_strs)}")

        return "\n".join(lines)
