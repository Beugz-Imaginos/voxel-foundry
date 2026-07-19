import os

# ---- Load .env file ----

def _load_env():
    """Load .env file from project root (no external dependency)."""
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    env_path = os.path.abspath(env_path)
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if key and key not in os.environ:
                os.environ[key] = value

_load_env()

# ---- Helpers ----

def _env(key, default):
    return os.environ.get(key, default)

def _env_bool(key, default):
    val = os.environ.get(key)
    if val is None:
        return default
    return val.lower() in ("true", "1", "yes")

def _env_int(key, default):
    val = os.environ.get(key)
    if val is None:
        return default
    return int(val)

def _env_float(key, default):
    val = os.environ.get(key)
    if val is None:
        return default
    return float(val)

# Chunk dimensions
CHUNK_WIDTH = 16   # X
CHUNK_DEPTH = 16   # Z
CHUNK_HEIGHT = 128 # Y

# World settings
SEA_LEVEL = 32
TERRAIN_BASE = 44
TERRAIN_AMPLITUDE = 28
VIEW_RADIUS = 8  # chunks in each direction
INITIAL_VIEW_RADIUS = _env_int("INITIAL_VIEW_RADIUS", 2)
MAX_LOADED_CHUNKS = _env_int("MAX_LOADED_CHUNKS", 2000)

# Block type IDs (0 = air)
BLOCK_AIR = 0
BLOCK_GRASS = 1
BLOCK_DIRT = 2
BLOCK_STONE = 3
BLOCK_WOOD = 4
BLOCK_SAND = 5
BLOCK_WATER = 6
BLOCK_LEAVES = 7
BLOCK_COBBLESTONE = 8
BLOCK_DIAMOND = 9
BLOCK_RUNE_STONE = 10
BLOCK_ARCANE_CRYSTAL = 11
BLOCK_OBSIDIAN = 12
BLOCK_DARK_WOOD = 13
BLOCK_MOONSTONE = 14
BLOCK_LUMINOUS_BRICK = 15

BLOCK_NAMES = {
    0: "air", 1: "grass", 2: "dirt", 3: "stone",
    4: "wood", 5: "sand", 6: "water", 7: "leaves", 8: "cobblestone",
    9: "diamond", 10: "rune stone", 11: "arcane crystal", 12: "obsidian",
    13: "dark wood", 14: "moonstone", 15: "luminous brick",
}

PLACEABLE_BLOCK_IDS = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15})

# Metadata bit flags
META_BLOOD = 0x10  # bit 4: blood stain on block surface

# Diamond block metadata: bits 5-7 store damage hits (0-5)
META_DIAMOND_DAMAGE_SHIFT = 5
META_DIAMOND_DAMAGE_MASK = 0xE0
DIAMOND_HITS_REQUIRED = 5
DIAMOND_SPAWN_CHANCE = 0.0005
DIAMOND_MAX_Y = 20

# Server settings
HOST = "0.0.0.0"
PORT = 5000
MAX_PLAYERS = 5
WORLD_SEED = _env_int("WORLD_SEED", 42)
SPAWN_X = _env_int("SPAWN_X", 8)
SPAWN_Z = _env_int("SPAWN_Z", 8)
PROTOCOL_VERSION = 2

# Persistence / public access
DATA_DIR = os.path.abspath(_env(
    "DATA_DIR",
    os.path.join(os.path.dirname(__file__), "..", "data"),
))
WORLD_DB_PATH = os.path.join(DATA_DIR, "world.sqlite3")
SAVE_INTERVAL = float(_env("SAVE_INTERVAL", "5"))
BACKUP_INTERVAL = _env_int("BACKUP_INTERVAL", 1800)
BACKUP_KEEP = _env_int("BACKUP_KEEP", 48)
FRIEND_ACCESS_CODE = _env("FRIEND_ACCESS_CODE", "")
WORLD_COORD_LIMIT = _env_int("WORLD_COORD_LIMIT", 100000)

# Network limits (per connection)
MAX_MOVES_PER_SECOND = _env_int("MAX_MOVES_PER_SECOND", 20)
MAX_BLOCK_OPS_PER_SECOND = _env_int("MAX_BLOCK_OPS_PER_SECOND", 20)
MAX_CHAT_PER_10_SECONDS = _env_int("MAX_CHAT_PER_10_SECONDS", 5)

# Player physics
PLAYER_SPEED = 5.0
JUMP_VELOCITY = 8.0
GRAVITY = 20.0

# === Bot configuration (overridable via .env) ===
BOT_ENABLED = _env_bool("BOT_ENABLED", True)
BOT_NAME = _env("BOT_NAME", "[BOT] Compagnon")
BOT_ID = "bot-0001"
BOT_PERSONALITY = _env("BOT_PERSONALITY", "Tu es un compagnon dans un jeu de construction voxel multijoueur. Parle en francais comme un vrai gamer.")

# AI provider: "ollama" or "openai"
AI_PROVIDER = _env("AI_PROVIDER", "ollama").lower()

# Ollama settings
OLLAMA_URL = _env("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = _env("OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_TIMEOUT = _env_int("OLLAMA_TIMEOUT", 10)

# OpenAI settings
OPENAI_API_KEY = _env("OPENAI_API_KEY", "")
OPENAI_MODEL = _env("OPENAI_MODEL", "gpt-4o-mini")

# Bot behavior timing
BOT_TICK_RATE = 6              # ticks per second
BOT_THINK_INTERVAL = float(_env("BOT_THINK_INTERVAL", "300"))  # seconds between autonomous messages
BOT_CHAT_RESPONSE_DELAY = 0.2 # seconds delay before chat response
BOT_MOVE_SPEED = 4.0          # blocks per second
BOT_FOLLOW_DISTANCE = 5.0     # distance when following (called by player)
BOT_MAX_FOLLOW_DISTANCE = 60.0  # safety teleport if too far
BOT_MIN_DISTANCE = 2.0        # minimum distance from players

# Building
BOT_BUILD_INTERVAL = 0.05     # seconds between placing blocks (20 blocks/sec)
BOT_MAX_BLOCKS_PER_JOB = _env_int("BOT_MAX_BLOCKS_PER_JOB", 5000)
BOT_PREVIEW_TTL = _env_int("BOT_PREVIEW_TTL", 120)
BOT_UNDO_TTL = _env_int("BOT_UNDO_TTL", 600)
AI_PROVIDER_ORDER = [
    item.strip().lower()
    for item in _env("AI_PROVIDER_ORDER", "ollama,openai").split(",")
    if item.strip()
]

# Memory
BOT_MEMORY_MAX_MESSAGES = 50
BOT_MEMORY_MAX_EVENTS = 30

# === Projectile / FPS settings ===
PROJECTILE_SPEED = 40.0
PROJECTILE_DAMAGE = 25
PROJECTILE_LIFETIME = 3.0
PROJECTILE_BLOCK_DAMAGE = True
PLAYER_MAX_HP = 100
PLAYER_RESPAWN_TIME = 3.0
SHOOT_COOLDOWN = 0.15

# === Day/Night Cycle ===
DAY_NIGHT_CYCLE = _env_bool("DAY_NIGHT_CYCLE", True)
DAY_DURATION = _env_int("DAY_DURATION", 240)  # seconds for a full day

# === Textures ===
TEXTURES_ENABLED = _env_bool("TEXTURES_ENABLED", True)

# === Water fluid mechanics ===
WATER_SOURCE_LEVEL = 7
WATER_MAX_SPREAD = 7
WATER_TICK_RATE = 4            # Hz (250ms per tick)
WATER_MAX_UPDATES_PER_TICK = 512

# === Portal system ===
PORTAL_COOLDOWN = 1.0           # seconds between teleportations
PORTAL_WIDTH = 3                # portal width in blocks
PORTAL_HEIGHT = 3               # portal height in blocks
PORTAL_MAX_DISTANCE = 50.0      # max raycast distance for portal gun

# === Creatures ===
CREATURE_TICK_RATE = 6          # Hz
CREATURE_SPAWN_RADIUS = 30     # distance from player to spawn
CREATURE_DESPAWN_RADIUS = 60   # distance to despawn
CREATURE_MAX_PER_AREA = _env_int("MAX_RABBITS", 10)  # max creatures (configurable via .env)
RABBIT_SPEED = 1.8
RABBIT_HP = 10

# Wolf creature
WOLF_MAX = _env_int("MAX_WOLVES", 2)           # max wolves alive at once
WOLF_SPAWN_RABBIT_THRESHOLD = _env_int("WOLF_SPAWN_RABBIT_THRESHOLD", 5)
WOLF_SPEED = 2.2                               # slightly faster than rabbit
WOLF_HP = 30
WOLF_DAMAGE = 10                               # melee damage to player
WOLF_ATTACK_RANGE = 0.8                        # melee range
WOLF_DETECT_RANGE = 4.0                        # player detection range
WOLF_RABBIT_HUNT_RANGE = 20.0                  # rabbit detection range
WOLF_EAT_DURATION = 5.0                        # seconds spent eating killed prey
WOLF_ATTACK_COOLDOWN = 1.5                     # seconds between melee attacks

# === Rare world events ===
WORLD_EVENTS_ENABLED = _env_bool("WORLD_EVENTS_ENABLED", True)
WORLD_EVENT_INTERVAL_MIN = _env_float("WORLD_EVENT_INTERVAL_MIN", 48.0)
WORLD_EVENT_INTERVAL_MAX = _env_float("WORLD_EVENT_INTERVAL_MAX", 76.0)
WORLD_EVENT_DURATION = _env_float("WORLD_EVENT_DURATION", 95.0)

# === Bot Voice (edge-tts) ===
BOT_VOICE_ENABLED = _env_bool("BOT_VOICE_ENABLED", False)
BOT_VOICE_NAME = _env("BOT_VOICE_NAME", "fr-FR-DeniseNeural")

# === Microphone / Voice Recognition ===
MIC_ENABLED = _env_bool("MIC_ENABLED", False)
