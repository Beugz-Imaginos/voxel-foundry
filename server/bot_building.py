"""Bot building: structure blueprints and block-by-block placement."""

import logging

logger = logging.getLogger("bot.building")


def _generate_house():
    """9x9x5 wooden house with cobblestone floor, windows, and leaf roof."""
    blocks = []
    W, D, H = 9, 9, 5
    WOOD, COBBLE, LEAVES = 4, 8, 7

    # Floor
    for x in range(W):
        for z in range(D):
            blocks.append((x, 0, z, COBBLE))

    # Walls (hollow)
    for y in range(1, H):
        for x in range(W):
            for z in range(D):
                if x == 0 or x == W - 1 or z == 0 or z == D - 1:
                    # Door opening at center front (4, 1-2, 0)
                    if z == 0 and x == 4 and y <= 2:
                        continue
                    # Windows: two per side wall, one per back wall
                    if y == 2:
                        # Side walls
                        if (x == 0 or x == W - 1) and z in (3, 6):
                            continue
                        # Back wall
                        if z == D - 1 and x in (3, 5):
                            continue
                        # Front wall (beside door)
                        if z == 0 and x in (2, 6):
                            continue
                    blocks.append((x, y, z, WOOD))

    # Roof (peaked leaves — two layers)
    for x in range(-1, W + 1):
        for z in range(-1, D + 1):
            blocks.append((x, H, z, LEAVES))
    # Second roof layer (narrower, peaked)
    for x in range(1, W - 1):
        for z in range(1, D - 1):
            blocks.append((x, H + 1, z, LEAVES))

    return blocks


def _generate_tower():
    """5x5x14 epic stone tower with arrow slits, lookout platform and battlements."""
    blocks = []
    STONE, COBBLE, WOOD = 3, 8, 4
    W, D, H = 5, 5, 12

    # Walls
    for y in range(H):
        for x in range(W):
            for z in range(D):
                if x == 0 or x == W - 1 or z == 0 or z == D - 1:
                    # Door opening at center front
                    if z == 0 and x == 2 and y <= 2:
                        continue
                    # Arrow slits (narrow windows) every 3 levels on side walls
                    if y in (4, 7, 10) and y > 0:
                        if (x == 0 or x == W - 1) and z == 2:
                            continue
                        if (z == 0 or z == D - 1) and x == 2:
                            continue
                    blocks.append((x, y, z, STONE))

    # Internal floors at y=4 and y=8 (wooden platforms)
    for platform_y in (4, 8):
        for x in range(1, W - 1):
            for z in range(1, D - 1):
                # Leave a hole for ladder/access (center)
                if x == 2 and z == 2:
                    continue
                blocks.append((x, platform_y, z, WOOD))

    # Top platform (stone floor at H)
    for x in range(W):
        for z in range(D):
            blocks.append((x, H, z, STONE))

    # Lookout extension: wider platform at top (7x7 overhang)
    for x in range(-1, W + 1):
        for z in range(-1, D + 1):
            # Skip inner area (already placed)
            if 0 <= x < W and 0 <= z < D:
                continue
            blocks.append((x, H, z, COBBLE))

    # Battlements on the lookout edge
    for x in range(-1, W + 1):
        for z in range(-1, D + 1):
            if x == -1 or x == W or z == -1 or z == D:
                # Alternating merlons
                if (x + z) % 2 == 0:
                    blocks.append((x, H + 1, z, STONE))

    # Corner pillars rising above battlements
    for cx, cz in [(-1, -1), (-1, D), (W, -1), (W, D)]:
        blocks.append((cx, H + 1, cz, STONE))
        blocks.append((cx, H + 2, cz, STONE))

    return blocks


def _generate_wall():
    """10x3x1 cobblestone wall."""
    blocks = []
    for x in range(10):
        for y in range(3):
            blocks.append((x, y, 0, 8))
    return blocks


def _generate_tree():
    """Decorative tree."""
    blocks = []
    WOOD, LEAVES = 4, 7
    for y in range(5):
        blocks.append((0, y, 0, WOOD))
    for dy in range(3):
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                if abs(dx) == 2 and abs(dz) == 2:
                    continue
                if dy == 2 and (abs(dx) > 1 or abs(dz) > 1):
                    continue
                blocks.append((dx, 5 + dy, dz, LEAVES))
    return blocks


def _generate_fountain():
    """5x3x5 stone fountain."""
    blocks = []
    STONE = 3
    for x in range(5):
        for z in range(5):
            if x == 0 or x == 4 or z == 0 or z == 4:
                blocks.append((x, 0, z, STONE))
    blocks.append((2, 0, 2, STONE))
    blocks.append((2, 1, 2, STONE))
    blocks.append((2, 2, 2, STONE))
    return blocks


def _generate_pillar():
    """Monumental 3x20x3 stone pillar with base, fluted shaft, and capital."""
    blocks = []
    STONE, COBBLE = 3, 8

    # Wide base (5x2x5)
    for x in range(-2, 3):
        for z in range(-2, 3):
            blocks.append((x, 0, z, COBBLE))
            blocks.append((x, 1, z, COBBLE))

    # Stepped base transition (3x1x3)
    for x in range(-1, 2):
        for z in range(-1, 2):
            blocks.append((x, 2, z, STONE))

    # Main shaft (3x14x3 with hollow fluting)
    for y in range(3, 17):
        for x in range(-1, 2):
            for z in range(-1, 2):
                # Hollow center for fluted effect (only walls)
                if x == 0 and z == 0:
                    continue
                blocks.append((x, y, z, STONE))

    # Capital (5x3x5 ornamental top)
    for x in range(-1, 2):
        for z in range(-1, 2):
            blocks.append((x, 17, z, STONE))
    for x in range(-2, 3):
        for z in range(-2, 3):
            blocks.append((x, 18, z, COBBLE))
            blocks.append((x, 19, z, COBBLE))

    # Crown detail (3x1x3 on top)
    for x in range(-1, 2):
        for z in range(-1, 2):
            blocks.append((x, 20, z, STONE))

    return blocks


def _generate_bridge():
    """8x1x3 wooden bridge with railings."""
    blocks = []
    WOOD = 4
    for x in range(8):
        for z in range(3):
            blocks.append((x, 0, z, WOOD))
    for x in range(8):
        blocks.append((x, 1, 0, WOOD))
        blocks.append((x, 1, 2, WOOD))
    return blocks


BLUEPRINTS = {
    "maison": {
        "description": "une maison en bois",
        "blocks": _generate_house(),
    },
    "tour": {
        "description": "une grande tour de guet en pierre",
        "blocks": _generate_tower(),
    },
    "mur": {
        "description": "un mur en pave",
        "blocks": _generate_wall(),
    },
    "arbre": {
        "description": "un arbre en bois et feuilles",
        "blocks": _generate_tree(),
    },
    "fontaine": {
        "description": "une fontaine en pierre",
        "blocks": _generate_fountain(),
    },
    "pilier": {
        "description": "un pilier monumental en pierre",
        "blocks": _generate_pillar(),
    },
    "pont": {
        "description": "un petit pont en bois",
        "blocks": _generate_bridge(),
    },
}


# Aliases: common LLM variations -> canonical BLUEPRINTS key
_STRUCTURE_ALIASES = {
    "house": "maison", "home": "maison", "cabane": "maison", "hutte": "maison",
    "tower": "tour", "tourelle": "tour",
    "wall": "mur", "muraille": "mur",
    "tree": "arbre",
    "fountain": "fontaine",
    "pillar": "pilier", "colonne": "pilier",
    "bridge": "pont", "passerelle": "pont",
}

_STRIP_PREFIXES = [
    "une ", "un ", "la ", "le ", "les ", "des ", "du ",
    "de la ", "petit ", "petite ", "grande ", "grand ",
]


def _normalize_structure_name(raw_name):
    """Normalize LLM-provided structure name to match BLUEPRINTS keys."""
    if not raw_name:
        return None

    name = raw_name.strip().lower()

    # Direct match
    if name in BLUEPRINTS:
        return name

    # Strip French articles / adjectives
    for prefix in _STRIP_PREFIXES:
        if name.startswith(prefix):
            stripped = name[len(prefix):].strip()
            if stripped in BLUEPRINTS:
                return stripped
            name = stripped

    # Check aliases
    if name in _STRUCTURE_ALIASES:
        return _STRUCTURE_ALIASES[name]

    # Partial match: blueprint key contained in the name
    for key in BLUEPRINTS:
        if key in name:
            return key

    return None


class BuildPlanner:
    """Manages an active build: holds the blueprint and yields blocks one at a time."""

    def __init__(self):
        self.active_plan = None
        self.plan_index = 0
        self.plan_description = ""
        self.origin = (0, 0, 0)

    def start_build(self, structure_name, origin_x, origin_y, origin_z):
        """Start building a structure. Returns True if valid."""
        canonical = _normalize_structure_name(structure_name)
        if not canonical:
            logger.warning(f"Unknown structure: '{structure_name}' (no match)")
            return False

        blueprint = BLUEPRINTS[canonical]
        self.plan_description = blueprint["description"]
        self.active_plan = [
            (origin_x + dx, origin_y + dy, origin_z + dz, block_type)
            for dx, dy, dz, block_type in blueprint["blocks"]
        ]
        self.plan_index = 0
        self.origin = (origin_x, origin_y, origin_z)
        logger.info(f"Build started: '{structure_name}' -> '{canonical}' ({len(self.active_plan)} blocks)")
        return True

    def start_creative_build(self, blocks, origin_x, origin_y, origin_z, description="construction creative"):
        """Start building from an LLM-generated block list.

        Args:
            blocks: list of (dx, dy, dz, block_type) tuples (relative coords)
            origin_x, origin_y, origin_z: world position for origin
            description: human-readable description for status messages
        """
        if not blocks:
            logger.warning("Creative build: empty block list")
            return False

        self.plan_description = description
        self.active_plan = [
            (origin_x + dx, origin_y + dy, origin_z + dz, block_type)
            for dx, dy, dz, block_type in blocks
        ]
        self.plan_index = 0
        self.origin = (origin_x, origin_y, origin_z)
        logger.info(f"Creative build started: '{description}' ({len(self.active_plan)} blocks)")
        return True

    def next_block(self):
        """Return the next (x, y, z, block_type) to place, or None if done."""
        if self.active_plan is None or self.plan_index >= len(self.active_plan):
            self.active_plan = None
            return None
        block = self.active_plan[self.plan_index]
        self.plan_index += 1
        return block

    def is_building(self):
        return self.active_plan is not None

    def cancel(self):
        self.active_plan = None
        self.plan_index = 0

    def progress_string(self):
        if not self.active_plan:
            return ""
        return f"{self.plan_index}/{len(self.active_plan)}"
