export const CHUNK_WIDTH = 16;
export const CHUNK_DEPTH = 16;
export const CHUNK_HEIGHT = 128;

export const BLOCK_AIR = 0;
export const BLOCK_GRASS = 1;
export const BLOCK_DIRT = 2;
export const BLOCK_STONE = 3;
export const BLOCK_WOOD = 4;
export const BLOCK_SAND = 5;
export const BLOCK_WATER = 6;
export const BLOCK_LEAVES = 7;
export const BLOCK_COBBLESTONE = 8;
export const BLOCK_DIAMOND = 9;

// Metadata bit flags
export const META_BLOOD = 0x10; // bit 4: blood stain
export const META_DIAMOND_DAMAGE_SHIFT = 5;
export const META_DIAMOND_DAMAGE_MASK = 0xE0; // bits 5-7: diamond damage level (0-5)

// Colors for each block type (top, side, bottom) — vibrant Minecraft-inspired palette
export const BLOCK_COLORS = {
    [BLOCK_GRASS]:       { top: 0x5D9E2B, side: 0x7A5C34, bottom: 0x6B4B28 },
    [BLOCK_DIRT]:        { top: 0x8B6A3E, side: 0x7A5C34, bottom: 0x6B4B28 },
    [BLOCK_STONE]:       { top: 0x9A9A9A, side: 0x8A8A8A, bottom: 0x787878 },
    [BLOCK_WOOD]:        { top: 0xA88654, side: 0x7B5B32, bottom: 0xA88654 },
    [BLOCK_SAND]:        { top: 0xE8D9A0, side: 0xDBC888, bottom: 0xCDB870 },
    [BLOCK_WATER]:       { top: 0x3B7DD8, side: 0x2E6BC0, bottom: 0x2058A0 },
    [BLOCK_LEAVES]:      { top: 0x3A9A3A, side: 0x2E8230, bottom: 0x266B26 },
    [BLOCK_COBBLESTONE]: { top: 0x7D7D7D, side: 0x6B6B6B, bottom: 0x5A5A5A },
    [BLOCK_DIAMOND]:     { top: 0x4EEEDD, side: 0x38C8C8, bottom: 0x28A0A8 },
};

export const BLOCK_NAMES = {
    [BLOCK_GRASS]: "Herbe",
    [BLOCK_DIRT]: "Terre",
    [BLOCK_STONE]: "Pierre",
    [BLOCK_WOOD]: "Bois",
    [BLOCK_SAND]: "Sable",
    [BLOCK_WATER]: "Eau",
    [BLOCK_LEAVES]: "Feuilles",
    [BLOCK_COBBLESTONE]: "Pav\u00e9",
    [BLOCK_DIAMOND]: "Diamant",
};

// Blocks the player can select in the hotbar
export const PLACEABLE_BLOCKS = [
    BLOCK_GRASS, BLOCK_DIRT, BLOCK_STONE, BLOCK_WOOD,
    BLOCK_SAND, BLOCK_WATER, BLOCK_COBBLESTONE, BLOCK_LEAVES,
];

export const PLAYER_HEIGHT = 1.8;
export const PLAYER_EYE_HEIGHT = 1.6;
export const PLAYER_WIDTH = 0.6;
export const PLAYER_SPEED = 5.0;
export const JUMP_VELOCITY = 8.0;
export const GRAVITY = 20.0;
export const REACH_DISTANCE = 6.0;

// Projectile / FPS
export const PROJECTILE_SPEED = 40.0;
export const SHOOT_COOLDOWN = 0.15;

// Flight
export const FLY_SPEED = 12.0;

// Water fluid mechanics
export const WATER_SOURCE_LEVEL = 7;
