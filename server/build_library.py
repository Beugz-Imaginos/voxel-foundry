"""Deterministic biome-aware fantasy architecture for companion builds."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from server.config import (
    BLOCK_ARCANE_CRYSTAL,
    BLOCK_COBBLESTONE,
    BLOCK_DARK_WOOD,
    BLOCK_GRASS,
    BLOCK_LEAVES,
    BLOCK_LUMINOUS_BRICK,
    BLOCK_MOONSTONE,
    BLOCK_OBSIDIAN,
    BLOCK_RUNE_STONE,
    BLOCK_SAND,
    BLOCK_STONE,
    BLOCK_WOOD,
)
from server.terrain import (
    BIOME_DESERT,
    BIOME_FOREST,
    BIOME_HILLS,
    BIOME_MOUNTAINS,
    BIOME_PLAINS,
)


BIOME_NAMES = {
    BIOME_PLAINS: "Prairies d'Aube",
    BIOME_FOREST: "Bois des Murmures",
    BIOME_HILLS: "Hautes Landes",
    BIOME_MOUNTAINS: "Cimes de Verre",
    BIOME_DESERT: "Dunes Solaires",
}


@dataclass(frozen=True)
class Palette:
    foundation: int
    wall: int
    trim: int
    roof: int
    glow: int
    organic: int


PALETTES = {
    BIOME_PLAINS: Palette(BLOCK_COBBLESTONE, BLOCK_RUNE_STONE, BLOCK_WOOD, BLOCK_DARK_WOOD, BLOCK_LUMINOUS_BRICK, BLOCK_LEAVES),
    BIOME_FOREST: Palette(BLOCK_RUNE_STONE, BLOCK_DARK_WOOD, BLOCK_WOOD, BLOCK_LEAVES, BLOCK_ARCANE_CRYSTAL, BLOCK_LEAVES),
    BIOME_HILLS: Palette(BLOCK_COBBLESTONE, BLOCK_MOONSTONE, BLOCK_RUNE_STONE, BLOCK_DARK_WOOD, BLOCK_ARCANE_CRYSTAL, BLOCK_GRASS),
    BIOME_MOUNTAINS: Palette(BLOCK_OBSIDIAN, BLOCK_MOONSTONE, BLOCK_RUNE_STONE, BLOCK_OBSIDIAN, BLOCK_ARCANE_CRYSTAL, BLOCK_STONE),
    BIOME_DESERT: Palette(BLOCK_SAND, BLOCK_LUMINOUS_BRICK, BLOCK_RUNE_STONE, BLOCK_OBSIDIAN, BLOCK_ARCANE_CRYSTAL, BLOCK_DARK_WOOD),
}


TITLES = {
    "tower": {
        BIOME_PLAINS: "Tour des Lucioles",
        BIOME_FOREST: "Flèche sylvestre",
        BIOME_HILLS: "Beffroi des Vents",
        BIOME_MOUNTAINS: "Aiguille de Givre",
        BIOME_DESERT: "Phare du Soleil",
    },
    "sanctuary": {
        BIOME_PLAINS: "Sanctuaire de l'Aube",
        BIOME_FOREST: "Temple des Racines",
        BIOME_HILLS: "Cercle des Murmures",
        BIOME_MOUNTAINS: "Autel du Ciel Gelé",
        BIOME_DESERT: "Chapelle du Zénith",
    },
    "house": {
        BIOME_PLAINS: "Maison des Lanternes",
        BIOME_FOREST: "Refuge du Grand Chêne",
        BIOME_HILLS: "Longère des Hauts-Vents",
        BIOME_MOUNTAINS: "Loge du Cristallier",
        BIOME_DESERT: "Maison de l'Oasis",
    },
    "bridge": {
        BIOME_PLAINS: "Pont des Feux Follets",
        BIOME_FOREST: "Passerelle des Ramures",
        BIOME_HILLS: "Viaduc des Brumes",
        BIOME_MOUNTAINS: "Arche de Verre",
        BIOME_DESERT: "Pont du Méridien",
    },
    "fountain": {
        BIOME_PLAINS: "Fontaine aux Étoiles",
        BIOME_FOREST: "Jardin des Spores",
        BIOME_HILLS: "Source des Échos",
        BIOME_MOUNTAINS: "Source de Givre",
        BIOME_DESERT: "Oasis Astrale",
    },
    "fortress": {
        BIOME_PLAINS: "Citadelle de l'Aurore",
        BIOME_FOREST: "Bastion des Ronces",
        BIOME_HILLS: "Fort des Hautes-Brumes",
        BIOME_MOUNTAINS: "Forteresse du Verre Noir",
        BIOME_DESERT: "Kasbah du Soleil",
    },
    "grove": {
        BIOME_PLAINS: "Arbre aux Mille Lanternes",
        BIOME_FOREST: "Chêne-Cœur ancestral",
        BIOME_HILLS: "Arbre des Vents",
        BIOME_MOUNTAINS: "Arbre de Cristal",
        BIOME_DESERT: "Palmier des Astres",
    },
}


ARCHETYPE_KEYWORDS = {
    "fortress": ("chateau", "forteresse", "citadelle", "bastion", "rempart", "muraille", "mur"),
    "grove": ("arbre", "bosquet", "chene", "palmier", "arbre sanctuaire"),
    "bridge": ("pont", "passerelle", "viaduc", "arche"),
    "fountain": ("fontaine", "jardin", "oasis", "source", "bassin"),
    "house": ("maison", "cabane", "refuge", "loge", "longere", "auberge"),
    "sanctuary": ("sanctuaire", "temple", "chapelle", "autel", "cercle", "monument"),
    "tower": ("tour", "phare", "beffroi", "donjon", "aiguille", "observatoire"),
}


@dataclass(frozen=True)
class BuildDesign:
    archetype: str
    title: str
    biome: int
    biome_name: str
    blocks: list[tuple[int, int, int, int]]
    source: str = "library"


class VoxelPlan:
    """Small overwrite-friendly toolkit for layered voxel silhouettes."""

    def __init__(self):
        self._blocks: dict[tuple[int, int, int], int] = {}

    def put(self, x, y, z, block):
        if y >= 0:
            self._blocks[(int(x), int(y), int(z))] = int(block)

    def fill(self, x1, x2, y1, y2, z1, z2, block):
        for y in range(y1, y2 + 1):
            for x in range(x1, x2 + 1):
                for z in range(z1, z2 + 1):
                    self.put(x, y, z, block)

    def square_ring(self, radius_x, radius_z, y, block, step=1):
        for x in range(-radius_x, radius_x + 1, step):
            self.put(x, y, -radius_z, block)
            self.put(x, y, radius_z, block)
        for z in range(-radius_z + step, radius_z, step):
            self.put(-radius_x, y, z, block)
            self.put(radius_x, y, z, block)

    def disc(self, radius, y, block, inner=0):
        outer_sq = (radius + 0.35) ** 2
        inner_sq = max(0, inner - 0.45) ** 2
        for x in range(-radius, radius + 1):
            for z in range(-radius, radius + 1):
                distance = x * x + z * z
                if inner_sq <= distance <= outer_sq:
                    self.put(x, y, z, block)

    def pillar(self, x, z, y1, y2, block, cap=None):
        for y in range(y1, y2 + 1):
            self.put(x, y, z, block)
        if cap is not None:
            self.put(x, y2 + 1, z, cap)

    def line_x(self, x1, x2, y, z, block):
        for x in range(x1, x2 + 1):
            self.put(x, y, z, block)

    def line_z(self, z1, z2, y, x, block):
        for z in range(z1, z2 + 1):
            self.put(x, y, z, block)

    def finish(self):
        # Materialize foundations first, then grow each layer from its center.
        ordered = sorted(self._blocks.items(), key=lambda item: (item[0][1], abs(item[0][0]) + abs(item[0][2]), item[0][2], item[0][0]))
        return [(x, y, z, block) for (x, y, z), block in ordered]


def _normalize(text):
    text = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def classify_archetype(prompt):
    normalized = _normalize(prompt)
    for archetype, keywords in ARCHETYPE_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            return archetype
    return "tower"


def describe_design(prompt, biome):
    biome = biome if biome in PALETTES else BIOME_PLAINS
    archetype = classify_archetype(prompt)
    return archetype, TITLES[archetype][biome], BIOME_NAMES[biome]


def create_build_design(prompt, biome):
    biome = biome if biome in PALETTES else BIOME_PLAINS
    archetype, title, biome_name = describe_design(prompt, biome)
    plan = VoxelPlan()
    palette = PALETTES[biome]
    builders = {
        "tower": _build_tower,
        "sanctuary": _build_sanctuary,
        "house": _build_house,
        "bridge": _build_bridge,
        "fountain": _build_fountain,
        "fortress": _build_fortress,
        "grove": _build_grove,
    }
    builders[archetype](plan, palette, biome)
    _add_biome_signature(plan, palette, biome, archetype)
    return BuildDesign(archetype, title, biome, biome_name, plan.finish())


def architectural_brief(prompt, biome):
    """Add a concise art-direction constraint to LLM-generated plans."""
    biome = biome if biome in PALETTES else BIOME_PLAINS
    archetype, title, biome_name = describe_design(prompt, biome)
    palette = PALETTES[biome]
    material_names = {
        BLOCK_STONE: "pierre", BLOCK_WOOD: "bois", BLOCK_SAND: "sable",
        BLOCK_LEAVES: "feuilles", BLOCK_COBBLESTONE: "pavé",
        BLOCK_RUNE_STONE: "pierre runique", BLOCK_ARCANE_CRYSTAL: "cristal arcanique",
        BLOCK_OBSIDIAN: "obsidienne", BLOCK_DARK_WOOD: "bois sombre",
        BLOCK_MOONSTONE: "pierre lunaire", BLOCK_LUMINOUS_BRICK: "brique lumineuse",
    }
    materials = ", ".join(material_names[value] for value in (
        palette.foundation, palette.wall, palette.trim, palette.roof, palette.glow,
    ))
    return (
        f"{prompt}\nDirection artistique obligatoire : {title}, dans le biome {biome_name}. "
        f"Privilégie {materials}. Donne une silhouette fantasy lisible, asymétrique par petits accents, "
        f"avec une entrée claire, des volumes creux praticables et des sources lumineuses intégrées. "
        f"Archétype attendu : {archetype}."
    )


def _build_tower(plan, palette, biome):
    plan.fill(-4, 4, 0, 0, -4, 4, palette.foundation)
    plan.square_ring(4, 4, 1, palette.trim)
    for y in range(1, 10):
        for x in range(-3, 4):
            for z in range(-3, 4):
                edge = abs(x) == 3 or abs(z) == 3
                door = z == -3 and x == 0 and y <= 2
                windows = y in (4, 7) and (
                    (abs(x) == 3 and z == 0) or (abs(z) == 3 and x == 0)
                )
                if edge and not door and not windows:
                    block = palette.trim if y in (1, 5, 9) else palette.wall
                    plan.put(x, y, z, block)
        if y in (3, 6):
            plan.fill(-2, 2, y, y, -2, 2, palette.roof)

    # Window hearts glow from every cardinal face.
    for x, z in ((-3, 0), (3, 0), (0, -3), (0, 3)):
        plan.put(x, 6, z, palette.glow)
    plan.fill(-4, 4, 10, 10, -4, 4, palette.roof)

    if biome == BIOME_HILLS:
        plan.square_ring(4, 4, 11, palette.trim, step=2)
        for x, z in ((-4, -4), (-4, 4), (4, -4), (4, 4)):
            plan.pillar(x, z, 11, 13, palette.trim, palette.glow)
        plan.pillar(0, 0, 11, 15, palette.roof, palette.glow)
    elif biome == BIOME_MOUNTAINS:
        for x, z, height in ((0, 0, 17), (-3, -3, 14), (3, -3, 14), (-3, 3, 14), (3, 3, 14)):
            plan.pillar(x, z, 11, height - 1, palette.roof, palette.glow)
    elif biome == BIOME_FOREST:
        plan.pillar(0, 0, 11, 15, palette.trim, palette.glow)
        for y, radius in ((11, 4), (12, 4), (13, 3)):
            plan.disc(radius, y, palette.organic)
    else:
        for layer, radius in enumerate((4, 3, 2, 1)):
            plan.fill(-radius, radius, 11 + layer, 11 + layer, -radius, radius, palette.roof)
        plan.pillar(0, 0, 15, 16 if biome == BIOME_DESERT else 15, palette.glow)


def _build_sanctuary(plan, palette, biome):
    plan.disc(7, 0, palette.foundation)
    plan.disc(6, 1, palette.wall)
    plan.disc(4, 2, palette.roof)
    plan.disc(3, 3, palette.trim)
    plan.fill(-1, 1, 4, 4, -1, 1, palette.glow)
    plan.put(0, 5, 0, BLOCK_ARCANE_CRYSTAL)

    pillars = ((-5, 0), (5, 0), (0, -5), (0, 5), (-4, -4), (4, -4), (-4, 4), (4, 4))
    for x, z in pillars:
        plan.pillar(x, z, 1, 6, palette.wall, palette.glow)
    plan.line_x(-5, 5, 6, 0, palette.trim)
    plan.line_z(-5, 5, 6, 0, palette.trim)
    plan.square_ring(4, 4, 6, palette.roof, step=2)

    # Ceremonial entry path and twin luminous sentinels.
    plan.fill(-1, 1, 1, 1, -9, -6, palette.trim)
    for x in (-2, 2):
        plan.pillar(x, -7, 1, 3, palette.wall, palette.glow)

    if biome == BIOME_FOREST:
        for x, z in pillars:
            plan.put(x, 4, z, palette.organic)
            plan.put(x, 5, z, palette.organic)
    elif biome == BIOME_DESERT:
        plan.disc(5, 7, palette.roof, inner=4)
        plan.pillar(0, 0, 6, 9, palette.glow)


def _build_house(plan, palette, biome):
    plan.fill(-5, 5, 0, 0, -4, 4, palette.foundation)
    plan.square_ring(5, 4, 1, palette.trim)
    for y in range(1, 5):
        for x in range(-5, 6):
            for z in range(-4, 5):
                edge = abs(x) == 5 or abs(z) == 4
                door = z == -4 and x in (0, 1) and y <= 2
                window = y in (2, 3) and (
                    (abs(x) == 5 and z in (-1, 1)) or (abs(z) == 4 and x in (-3, 3))
                )
                if edge and not door and not window:
                    plan.put(x, y, z, palette.trim if (x + z) % 5 == 0 else palette.wall)
    plan.fill(-4, 4, 1, 1, -3, 3, BLOCK_WOOD if biome != BIOME_DESERT else BLOCK_SAND)
    for x, z in ((-5, -1), (-5, 1), (5, -1), (5, 1), (-3, -4), (3, -4), (-3, 4), (3, 4)):
        plan.put(x, 2, z, palette.glow)

    if biome == BIOME_DESERT:
        plan.fill(-6, 6, 5, 5, -5, 5, palette.roof)
        plan.square_ring(6, 5, 6, palette.trim, step=2)
        plan.disc(2, 6, palette.glow, inner=1)
    else:
        # Steep gable with progressively narrowing roof planes.
        for layer, z_edge in enumerate((5, 4, 3, 2, 1, 0)):
            y = 5 + layer
            plan.line_x(-6, 6, y, -z_edge, palette.roof)
            plan.line_x(-6, 6, y, z_edge, palette.roof)
            if z_edge > 0:
                plan.line_z(-z_edge + 1, z_edge - 1, y, -5, palette.wall)
                plan.line_z(-z_edge + 1, z_edge - 1, y, 5, palette.wall)
        plan.line_x(-6, 6, 10, 0, palette.trim)

    plan.pillar(3, 1, 5, 9, palette.foundation, palette.glow)
    plan.fill(-1, 1, 1, 1, -6, -5, palette.trim)


def _build_bridge(plan, palette, biome):
    heights = {}
    for x in range(-10, 11):
        heights[x] = 2 + int(round((1 - abs(x) / 10) * 1.4))
        y = heights[x]
        plan.fill(x, x, y, y, -2, 2, palette.roof)
        plan.put(x, y, -3, palette.trim)
        plan.put(x, y, 3, palette.trim)
        if x % 4 == 0:
            plan.put(x, y + 1, -3, palette.wall)
            plan.put(x, y + 1, 3, palette.wall)
            plan.put(x, y + 2, -3, palette.glow)
            plan.put(x, y + 2, 3, palette.glow)

    # Broad anchoring stairs keep both ends traversable from ground level.
    for offset, x in enumerate(range(-13, -9)):
        plan.fill(x, x, offset // 2, offset // 2, -2, 2, palette.foundation)
    for offset, x in enumerate(range(13, 9, -1)):
        plan.fill(x, x, offset // 2, offset // 2, -2, 2, palette.foundation)

    for x in (-8, 0, 8):
        top = heights[x] - 1
        plan.fill(x - 1, x + 1, 0, max(0, top), -3, -3, palette.foundation)
        plan.fill(x - 1, x + 1, 0, max(0, top), 3, 3, palette.foundation)
    for x in (-11, 11):
        plan.pillar(x, -3, 0, 5, palette.wall, palette.glow)
        plan.pillar(x, 3, 0, 5, palette.wall, palette.glow)
        plan.line_z(-3, 3, 5, x, palette.trim)


def _build_fountain(plan, palette, biome):
    plan.disc(7, 0, palette.foundation)
    plan.disc(5, 1, palette.trim, inner=4)
    plan.disc(4, 1, BLOCK_MOONSTONE if biome != BIOME_DESERT else BLOCK_SAND)
    plan.disc(3, 2, palette.wall, inner=2)
    plan.disc(2, 2, palette.glow)
    plan.pillar(0, 0, 3, 7, palette.trim, palette.glow)
    for x, z, height in ((-1, 0, 6), (1, 0, 6), (0, -1, 5), (0, 1, 5)):
        plan.pillar(x, z, 3, height, palette.glow)

    # Four seating alcoves and lanterns make the landmark usable as a hub.
    for x, z in ((-7, 0), (7, 0), (0, -7), (0, 7)):
        if x:
            plan.line_z(-1, 1, 1, x, palette.roof)
        else:
            plan.line_x(-1, 1, 1, z, palette.roof)
    for x, z in ((-5, -5), (5, -5), (-5, 5), (5, 5)):
        plan.pillar(x, z, 1, 2, palette.wall, palette.glow)


def _build_fortress(plan, palette, biome):
    plan.fill(-7, 7, 0, 0, -6, 6, palette.foundation)

    # Outer curtain walls with an open three-block ceremonial gate.
    for y in range(1, 6):
        for x in range(-7, 8):
            for z in (-6, 6):
                gate = z == -6 and abs(x) <= 1 and y <= 3
                slit = y == 3 and x % 4 == 0
                if not gate and not slit:
                    plan.put(x, y, z, palette.trim if y in (1, 5) else palette.wall)
        for z in range(-5, 6):
            for x in (-7, 7):
                slit = y == 3 and z % 4 == 0
                if not slit:
                    plan.put(x, y, z, palette.trim if y in (1, 5) else palette.wall)

    # Four readable corner towers, each capped by a luminous beacon.
    for cx, cz in ((-6, -5), (6, -5), (-6, 5), (6, 5)):
        for y in range(1, 9):
            for x in range(cx - 1, cx + 2):
                for z in range(cz - 1, cz + 2):
                    if abs(x - cx) == 1 or abs(z - cz) == 1:
                        plan.put(x, y, z, palette.wall if y % 3 else palette.trim)
        plan.fill(cx - 2, cx + 2, 9, 9, cz - 2, cz + 2, palette.roof)
        for ox, oz in ((-2, -2), (-2, 2), (2, -2), (2, 2)):
            plan.pillar(cx + ox, cz + oz, 10, 10, palette.trim, palette.glow)

    # Raised inner keep leaves a courtyard around it and a direct gate axis.
    for y in range(1, 8):
        for x in range(-3, 4):
            for z in range(0, 5):
                edge = abs(x) == 3 or z in (0, 4)
                door = z == 0 and x == 0 and y <= 2
                window = y in (3, 5) and ((abs(x) == 3 and z == 2) or (z == 4 and x == 0))
                if edge and not door and not window:
                    plan.put(x, y, z, palette.wall)
    plan.fill(-4, 4, 8, 8, -1, 5, palette.roof)
    for x in range(-4, 5, 2):
        plan.put(x, 9, -1, palette.trim)
        plan.put(x, 9, 5, palette.trim)
    for z in range(1, 5, 2):
        plan.put(-4, 9, z, palette.trim)
        plan.put(4, 9, z, palette.trim)
    plan.pillar(0, 2, 9, 12, palette.trim, palette.glow)
    plan.fill(-1, 1, 1, 1, -8, -7, palette.trim)


def _build_grove(plan, palette, biome):
    plan.disc(7, 0, palette.foundation)
    plan.disc(5, 1, palette.wall, inner=4)

    # Root buttresses make the trunk feel grounded and form natural seating.
    for x1, x2, z in ((-5, -2, 0), (2, 5, 0)):
        plan.line_x(x1, x2, 1, z, BLOCK_DARK_WOOD)
    for z1, z2, x in ((-5, -2, 0), (2, 5, 0)):
        plan.line_z(z1, z2, 1, x, BLOCK_DARK_WOOD)
    plan.fill(-1, 1, 1, 7, -1, 1, BLOCK_DARK_WOOD)

    # Layered branches carry the canopy beyond the square trunk silhouette.
    plan.line_x(-5, 5, 7, 0, palette.trim)
    plan.line_z(-5, 5, 8, 0, palette.trim)
    plan.line_x(-3, 3, 9, 2, palette.trim)
    plan.line_z(-3, 3, 9, -2, palette.trim)

    if biome == BIOME_MOUNTAINS:
        for x, z, height in ((0, 0, 15), (-4, 0, 12), (4, 0, 12), (0, -4, 13), (0, 4, 13), (-3, -3, 11), (3, 3, 11)):
            plan.pillar(x, z, 8, height - 1, BLOCK_OBSIDIAN, BLOCK_ARCANE_CRYSTAL)
    else:
        canopy = BLOCK_LEAVES
        for y, radius in ((8, 5), (9, 6), (10, 5), (11, 4)):
            plan.disc(radius, y, canopy)
        for x, z in ((-4, 0), (4, 0), (0, -4), (0, 4), (-3, -3), (3, 3)):
            plan.put(x, 8, z, palette.glow)

    # A crystal heart remains visible inside every regional variant.
    plan.put(0, 5, -1, palette.glow)
    plan.put(0, 6, -1, BLOCK_ARCANE_CRYSTAL)


def _add_biome_signature(plan, palette, biome, archetype):
    """Add a recognizable outer silhouette without disturbing entrances."""
    radius = 8 if archetype not in {"bridge", "house"} else 7
    positions = ((-radius, -radius), (radius, -radius), (-radius, radius), (radius, radius))

    if biome == BIOME_PLAINS:
        for x, z in positions:
            plan.pillar(x, z, 0, 2, palette.trim, palette.glow)
            plan.put(x - (1 if x > 0 else -1), 0, z, BLOCK_GRASS)
    elif biome == BIOME_FOREST:
        for x, z in positions:
            plan.pillar(x, z, 0, 3, BLOCK_DARK_WOOD)
            for ox, oz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                plan.put(x + ox, 4, z + oz, BLOCK_LEAVES)
    elif biome == BIOME_HILLS:
        for index, (x, z) in enumerate(positions):
            plan.pillar(x, z, 0, 3 + index % 2, BLOCK_MOONSTONE, palette.glow)
    elif biome == BIOME_MOUNTAINS:
        for index, (x, z) in enumerate(positions):
            plan.pillar(x, z, 0, 2 + index % 3, BLOCK_OBSIDIAN, BLOCK_ARCANE_CRYSTAL)
    elif biome == BIOME_DESERT:
        for x, z in positions:
            plan.fill(x - 1, x + 1, 0, 0, z - 1, z + 1, BLOCK_SAND)
            plan.pillar(x, z, 1, 4, BLOCK_RUNE_STONE, BLOCK_LUMINOUS_BRICK)
            plan.put(x, 5, z, BLOCK_ARCANE_CRYSTAL)
