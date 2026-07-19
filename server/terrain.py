"""Procedural terrain generation with biome variety, caves, and floating islands using simplex noise."""

from server.config import (
    CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT,
    SEA_LEVEL, TERRAIN_BASE, TERRAIN_AMPLITUDE,
    BLOCK_AIR, BLOCK_GRASS, BLOCK_DIRT, BLOCK_STONE,
    BLOCK_WOOD, BLOCK_SAND, BLOCK_WATER, BLOCK_LEAVES,
    BLOCK_COBBLESTONE, BLOCK_DIAMOND,
    BLOCK_RUNE_STONE, BLOCK_ARCANE_CRYSTAL, BLOCK_OBSIDIAN,
    BLOCK_DARK_WOOD, BLOCK_MOONSTONE, BLOCK_LUMINOUS_BRICK,
    DIAMOND_SPAWN_CHANCE, DIAMOND_MAX_Y,
)
from server.noise import OpenSimplex

# Biome types
BIOME_PLAINS = 0
BIOME_FOREST = 1
BIOME_HILLS = 2
BIOME_MOUNTAINS = 3
BIOME_DESERT = 4

VISTA_REGION_SIZE = 128
VISTA_RADIUS = 18


class TerrainGenerator:
    def __init__(self, seed):
        self.seed = int(seed)
        self.noise = OpenSimplex(seed)
        self.tree_noise = OpenSimplex(seed + 1)
        self.biome_noise = OpenSimplex(seed + 2)
        self.detail_noise = OpenSimplex(seed + 3)
        self.feature_noise = OpenSimplex(seed + 4)
        # Cave noise (3D) — spaghetti tunnels (two perpendicular channels)
        self.cave_noise_a = OpenSimplex(seed + 5)
        self.cave_noise_b = OpenSimplex(seed + 6)
        # Large cavern noise (3D)
        self.cavern_noise = OpenSimplex(seed + 7)
        # Floating island noise (3D)
        self.island_noise = OpenSimplex(seed + 8)
        self.island_noise2 = OpenSimplex(seed + 9)
        # Stalactite/stalagmite noise
        self.stalac_noise = OpenSimplex(seed + 10)
        # Diamond ore noise (3D)
        self.diamond_noise = OpenSimplex(seed + 11)
        self._vista_anchor_cache = {}

    def generate_chunk(self, chunk):
        """Fill a chunk with biome-driven procedural terrain, caves, and floating islands."""
        # Cache heights and biomes for this chunk
        height_map = {}
        biome_map = {}
        for x in range(CHUNK_WIDTH):
            for z in range(CHUNK_DEPTH):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z
                height, biome = self._get_height_and_biome(wx, wz)
                height_map[(x, z)] = height
                biome_map[(x, z)] = biome
                chunk.biomes[x + z * CHUNK_WIDTH] = biome

        # First pass: terrain blocks
        for x in range(CHUNK_WIDTH):
            for z in range(CHUNK_DEPTH):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z
                height = height_map[(x, z)]
                biome = biome_map[(x, z)]

                for y in range(CHUNK_HEIGHT):
                    if y == 0:
                        block = BLOCK_STONE  # bedrock
                    elif y < height - 4:
                        block = BLOCK_STONE
                    elif y < height:
                        # Sub-surface varies by biome
                        if biome == BIOME_DESERT:
                            block = BLOCK_SAND
                        elif biome == BIOME_MOUNTAINS and y > TERRAIN_BASE + 16:
                            block = BLOCK_STONE
                        else:
                            block = BLOCK_DIRT
                    elif y == height:
                        # Surface block varies by biome
                        if height <= SEA_LEVEL + 1:
                            block = BLOCK_SAND
                        elif biome == BIOME_DESERT:
                            block = BLOCK_SAND
                        elif biome == BIOME_MOUNTAINS and height > TERRAIN_BASE + 20:
                            block = BLOCK_STONE  # rocky peaks
                        else:
                            block = BLOCK_GRASS
                    elif y <= SEA_LEVEL:
                        block = BLOCK_WATER
                    else:
                        block = BLOCK_AIR
                    chunk.set_block(x, y, z, block)
                    # Mark generated water as source with level 7
                    if block == BLOCK_WATER:
                        chunk.set_metadata(x, y, z, 7 | 0x08)

        # Cave pass: carve tunnels and caverns
        self._carve_caves(chunk, height_map)

        # Diamond ore pass: rare veins in deep stone
        self._place_diamond_ore(chunk)

        # Floating islands pass
        self._generate_floating_islands(chunk)

        # Second pass: trees (biome-dependent density)
        self._place_trees(chunk)

        # Third pass: decorative features
        self._place_features(chunk)

        # Frequent biome storytelling between ordinary terrain and rare monuments.
        self._place_micro_site(chunk)

        # Mid-scale architecture gives ordinary chunks readable paths and silhouettes.
        self._place_architectural_accent(chunk)

        # Final pass: rare fantasy landmarks, always contained inside one chunk.
        self._place_landmark(chunk)

        # Regional citadels span several chunks but are generated independently.
        self._place_vista_citadels(chunk)

    def populate_chunk_biomes(self, chunk):
        """Populate biome columns for persisted chunks created before VFC2."""
        for x in range(CHUNK_WIDTH):
            for z in range(CHUNK_DEPTH):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z
                chunk.biomes[x + z * CHUNK_WIDTH] = self._get_biome(wx, wz)

    def _get_biome(self, wx, wz):
        """Determine biome type at world coordinates."""
        # Two noise layers for richer biome distribution
        # Very low frequency = very large biomes (~1500+ blocks each)
        b1 = self.biome_noise.noise2(wx * 0.0006, wz * 0.0006)
        b2 = self.biome_noise.noise2(wx * 0.0015 + 100, wz * 0.0015 + 100)

        # Combine — secondary layer has reduced influence for smoother boundaries
        val = (b1 + b2 * 0.3) / 1.3
        val = (val + 1.0) * 0.5  # normalize to [0, 1]

        # Balanced biome distribution — thresholds tuned to actual noise range
        # Noise values range ~0.20 to ~0.83, bell-curved around 0.5
        if val < 0.35:
            return BIOME_DESERT
        elif val < 0.46:
            return BIOME_PLAINS
        elif val < 0.57:
            return BIOME_FOREST
        elif val < 0.68:
            return BIOME_HILLS
        else:
            return BIOME_MOUNTAINS

    def _get_height_and_biome(self, wx, wz):
        """Get terrain height and biome at world coordinates."""
        biome = self._get_biome(wx, wz)

        # Base continental shape (large scale, lower freq = wider features)
        continental = self.noise.noise2(wx * 0.004, wz * 0.004)

        # Detail noise: 4 octaves for fine terrain features
        d1 = self.noise.noise2(wx * 0.02, wz * 0.02) * 0.50
        d2 = self.detail_noise.noise2(wx * 0.05, wz * 0.05) * 0.25
        d3 = self.detail_noise.noise2(wx * 0.10, wz * 0.10) * 0.125
        d4 = self.noise.noise2(wx * 0.20, wz * 0.20) * 0.0625
        detail = d1 + d2 + d3 + d4

        # Biome-specific terrain shaping (amplified for more dramatic landscapes)
        if biome == BIOME_PLAINS:
            # Gentle rolling plains
            h = TERRAIN_BASE + continental * 3 + detail * 4

        elif biome == BIOME_FOREST:
            # Moderate terrain with hills
            h = TERRAIN_BASE + 1 + continental * 4 + detail * 7

        elif biome == BIOME_HILLS:
            # Rolling hills with strong amplitude
            h = TERRAIN_BASE + 2 + continental * 7 + detail * TERRAIN_AMPLITUDE

        elif biome == BIOME_MOUNTAINS:
            # High peaks with ridged noise
            ridge = abs(self.feature_noise.noise2(wx * 0.015, wz * 0.015))
            h = TERRAIN_BASE + 4 + continental * 10 + detail * TERRAIN_AMPLITUDE + ridge * 15

        elif biome == BIOME_DESERT:
            # Flat with gentle dunes
            dune = self.feature_noise.noise2(wx * 0.03, wz * 0.03)
            h = TERRAIN_BASE - 1 + continental * 3 + dune * 4 + detail * 3

        else:
            h = TERRAIN_BASE + detail * TERRAIN_AMPLITUDE

        height = max(1, min(CHUNK_HEIGHT - 2, int(h)))
        return height, biome

    def _carve_caves(self, chunk, height_map):
        """Carve vast cave systems with surface protection and rare access shafts."""
        for x in range(CHUNK_WIDTH):
            for z in range(CHUNK_DEPTH):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z
                surface_y = height_map[(x, z)]

                # Protect the top 4 blocks below surface from cave carving
                # — prevents checkerboard holes in the landscape
                safe_zone_top = surface_y - 4

                # Rare access shafts (puits): use a separate low-freq noise
                # to punch vertical holes through the safe zone
                pit_val = self.stalac_noise.noise2(wx * 0.015, wz * 0.015)
                is_pit = pit_val > 0.82  # ~5% of surface gets a shaft

                if is_pit:
                    # Pits breach the safe zone — allow caves up to 1 block below surface
                    max_cave_y = surface_y - 1
                else:
                    max_cave_y = safe_zone_top

                if max_cave_y < 2:
                    continue

                for y in range(1, max_cave_y + 1):
                    block = chunk.get_block(x, y, z)
                    if block not in (BLOCK_STONE, BLOCK_DIRT, BLOCK_SAND, BLOCK_COBBLESTONE):
                        continue

                    # Don't carve near sea level if water above
                    if y <= SEA_LEVEL + 2:
                        has_water_above = False
                        for check_y in range(y + 1, min(y + 4, CHUNK_HEIGHT)):
                            if chunk.get_block(x, check_y, z) == BLOCK_WATER:
                                has_water_above = True
                                break
                        if has_water_above:
                            continue

                    depth_ratio = 1.0 - (y / surface_y)

                    # --- Wide spaghetti tunnels ---
                    freq = 0.04
                    na = self.cave_noise_a.noise3(wx * freq, y * freq, wz * freq)
                    nb = self.cave_noise_b.noise3(wx * freq, y * freq, wz * freq)
                    tunnel_threshold = 0.10 - depth_ratio * 0.03
                    is_tunnel = abs(na) < tunnel_threshold and abs(nb) < tunnel_threshold

                    # --- Massive caverns (inverted world feel) ---
                    cavern_freq = 0.012
                    cv = self.cavern_noise.noise3(wx * cavern_freq, y * cavern_freq * 0.5, wz * cavern_freq)
                    cavern_threshold = 0.55 - depth_ratio * 0.15
                    is_cavern = cv > cavern_threshold

                    if is_tunnel or is_cavern:
                        chunk.set_block(x, y, z, BLOCK_AIR)

        # Stalactites & stalagmites
        self._place_stalactites_stalagmites(chunk, height_map)

    def _place_diamond_ore(self, chunk):
        """Place rare diamond ore blocks in deep stone (y < DIAMOND_MAX_Y)."""
        for x in range(CHUNK_WIDTH):
            for z in range(CHUNK_DEPTH):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z
                for y in range(1, min(DIAMOND_MAX_Y + 1, CHUNK_HEIGHT)):
                    if chunk.get_block(x, y, z) != BLOCK_STONE:
                        continue
                    # 3D noise check for diamond vein clustering
                    dv = self.diamond_noise.noise3(wx * 0.08, y * 0.08, wz * 0.08)
                    if dv > (1.0 - DIAMOND_SPAWN_CHANCE * 100):
                        chunk.set_block(x, y, z, BLOCK_DIAMOND)

    def _place_stalactites_stalagmites(self, chunk, height_map):
        """Place stalactites (ceiling) and stalagmites (floor) in cave voids."""
        for x in range(CHUNK_WIDTH):
            for z in range(CHUNK_DEPTH):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z
                surface_y = height_map[(x, z)]

                for y in range(2, min(surface_y - 1, CHUNK_HEIGHT - 1)):
                    block = chunk.get_block(x, y, z)
                    if block != BLOCK_AIR:
                        continue

                    # Stalagmite (floor: solid below, air here)
                    below = chunk.get_block(x, y - 1, z)
                    if below == BLOCK_STONE:
                        sv = self.stalac_noise.noise2(wx * 0.3, wz * 0.3)
                        if sv > 0.5:
                            height = 1 + int((sv - 0.5) * 8)
                            height = min(height, 4)
                            for dy in range(height):
                                py = y + dy
                                if py < CHUNK_HEIGHT and chunk.get_block(x, py, z) == BLOCK_AIR:
                                    chunk.set_block(x, py, z, BLOCK_COBBLESTONE)
                                else:
                                    break

                    # Stalactite (ceiling: solid above, air here)
                    above = chunk.get_block(x, y + 1, z)
                    if above == BLOCK_STONE:
                        sv = self.stalac_noise.noise2(wx * 0.35 + 50, wz * 0.35 + 50)
                        if sv > 0.45:
                            height = 1 + int((sv - 0.45) * 10)
                            height = min(height, 5)
                            for dy in range(height):
                                py = y - dy
                                if py > 0 and chunk.get_block(x, py, z) == BLOCK_AIR:
                                    chunk.set_block(x, py, z, BLOCK_COBBLESTONE)
                                else:
                                    break

    def _generate_floating_islands(self, chunk):
        """Generate epic floating islands: inverted mountain peaks with sand undersides."""
        island_min_y = 80
        island_max_y = 120

        for x in range(CHUNK_WIDTH):
            for z in range(CHUNK_DEPTH):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z

                for y in range(island_min_y, island_max_y + 1):
                    freq_h = 0.007
                    freq_v = 0.018
                    n = self.island_noise.noise3(wx * freq_h, y * freq_v, wz * freq_h)

                    # Second noise for jagged peak shape
                    n2 = self.island_noise2.noise3(wx * 0.025, y * 0.04, wz * 0.025) * 0.25
                    combined = n + n2

                    # Asymmetric falloff: flat top, pointy bottom (inverted peak)
                    center_y = island_min_y + (island_max_y - island_min_y) * 0.7
                    if y >= center_y:
                        # Above center: gentle falloff (flat top)
                        dist = (y - center_y) / (island_max_y - center_y)
                        vertical_penalty = dist * 0.25
                    else:
                        # Below center: steep quadratic falloff (sharp inverted peak)
                        dist = (center_y - y) / (center_y - island_min_y)
                        vertical_penalty = dist * dist * 0.5

                    final_val = combined - vertical_penalty

                    if final_val > 0.78:
                        # Check if topmost block
                        above_val = 0.0
                        if y + 1 <= island_max_y:
                            na = self.island_noise.noise3(wx * freq_h, (y + 1) * freq_v, wz * freq_h)
                            na2 = self.island_noise2.noise3(wx * 0.025, (y + 1) * 0.04, wz * 0.025) * 0.25
                            if (y + 1) >= center_y:
                                d_a = ((y + 1) - center_y) / (island_max_y - center_y)
                                vp_a = d_a * 0.25
                            else:
                                d_a = (center_y - (y + 1)) / (center_y - island_min_y)
                                vp_a = d_a * d_a * 0.5
                            above_val = na + na2 - vp_a
                        is_top = above_val <= 0.78

                        # Check if bottommost block (inverted peak tip)
                        below_val = 0.0
                        if y - 1 >= island_min_y:
                            nb_n = self.island_noise.noise3(wx * freq_h, (y - 1) * freq_v, wz * freq_h)
                            nb_n2 = self.island_noise2.noise3(wx * 0.025, (y - 1) * 0.04, wz * 0.025) * 0.25
                            if (y - 1) >= center_y:
                                d_b = ((y - 1) - center_y) / (island_max_y - center_y)
                                vp_b = d_b * 0.25
                            else:
                                d_b = (center_y - (y - 1)) / (center_y - island_min_y)
                                vp_b = d_b * d_b * 0.5
                            below_val = nb_n + nb_n2 - vp_b
                        is_bottom = below_val <= 0.78

                        if is_top:
                            # Top surface: grass with possible tree
                            chunk.set_block(x, y, z, BLOCK_GRASS)
                            if 2 <= x < CHUNK_WIDTH - 2 and 2 <= z < CHUNK_DEPTH - 2:
                                if self.tree_noise.noise2(wx * 0.4, wz * 0.4) > 0.6:
                                    self._make_tree(chunk, x, y + 1, z)
                        elif is_bottom or y < center_y - 2:
                            # Underside: dripping sand
                            chunk.set_block(x, y, z, BLOCK_SAND)
                        elif final_val > 0.88:
                            # Deep core: stone
                            chunk.set_block(x, y, z, BLOCK_STONE)
                        else:
                            # Mid layer: dirt
                            chunk.set_block(x, y, z, BLOCK_DIRT)

    def _place_trees(self, chunk):
        """Place trees on grass blocks. Density varies by biome."""
        for x in range(2, CHUNK_WIDTH - 2):
            for z in range(2, CHUNK_DEPTH - 2):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z

                surface_y = self._find_surface(chunk, x, z)
                if surface_y is None:
                    continue

                surface_block = chunk.get_block(x, surface_y, z)
                if surface_block != BLOCK_GRASS:
                    continue

                biome = self._get_biome(wx, wz)

                # Desert: no trees
                if biome == BIOME_DESERT:
                    continue

                # Tree probability varies by biome
                tree_val = self.tree_noise.noise2(wx * 0.6, wz * 0.6)

                if biome == BIOME_FOREST:
                    threshold = 0.65  # moderate forest, well spaced
                elif biome == BIOME_PLAINS:
                    threshold = 0.93  # very rare isolated trees
                elif biome == BIOME_HILLS:
                    threshold = 0.82  # sparse
                elif biome == BIOME_MOUNTAINS:
                    threshold = 0.88  # very sparse
                else:
                    threshold = 0.85

                if tree_val <= threshold:
                    continue

                # Vary tree size using noise — all biomes get size variety
                size_val = self.detail_noise.noise2(wx * 0.25, wz * 0.25)
                if size_val > 0.5:
                    self._make_giant_tree(chunk, x, surface_y + 1, z)
                elif size_val > 0.0:
                    self._make_tall_tree(chunk, x, surface_y + 1, z)
                elif size_val > -0.4:
                    self._make_tree(chunk, x, surface_y + 1, z)
                else:
                    self._make_small_tree(chunk, x, surface_y + 1, z)

    def _place_features(self, chunk):
        """Place decorative features: rock outcrops, cobblestone patches."""
        for x in range(1, CHUNK_WIDTH - 1):
            for z in range(1, CHUNK_DEPTH - 1):
                wx = chunk.cx * CHUNK_WIDTH + x
                wz = chunk.cz * CHUNK_DEPTH + z

                surface_y = self._find_surface(chunk, x, z)
                if surface_y is None:
                    continue

                biome = self._get_biome(wx, wz)
                feat = self.feature_noise.noise2(wx * 0.8, wz * 0.8)

                # Mountain biome: occasional rock outcrops
                if biome == BIOME_MOUNTAINS and feat > 0.85:
                    surface_block = chunk.get_block(x, surface_y, z)
                    if surface_block in (BLOCK_GRASS, BLOCK_STONE):
                        # Small stone pillar (1-3 blocks)
                        h = 1 + int((feat - 0.85) * 20)
                        h = min(h, 3)
                        for dy in range(h):
                            py = surface_y + 1 + dy
                            if py < CHUNK_HEIGHT and chunk.get_block(x, py, z) == BLOCK_AIR:
                                chunk.set_block(x, py, z, BLOCK_STONE)

                # Hills biome: occasional cobblestone boulders
                elif biome == BIOME_HILLS and feat > 0.90:
                    surface_block = chunk.get_block(x, surface_y, z)
                    if surface_block == BLOCK_GRASS:
                        py = surface_y + 1
                        if py < CHUNK_HEIGHT and chunk.get_block(x, py, z) == BLOCK_AIR:
                            chunk.set_block(x, py, z, BLOCK_COBBLESTONE)

    def _chunk_roll(self, chunk, salt=0):
        """Return a stable pseudo-random value and hash for a chunk."""
        mixed = (
            chunk.cx * 374761393
            + chunk.cz * 668265263
            + self.seed * 2246822519
            + salt * 3266489917
        ) & 0xFFFFFFFF
        mixed = ((mixed ^ (mixed >> 13)) * 1274126177) & 0xFFFFFFFF
        mixed ^= mixed >> 16
        return mixed / 0xFFFFFFFF, mixed

    def _place_micro_site(self, chunk):
        """Place a compact biome-specific story site in roughly one chunk out of three."""
        roll, mixed = self._chunk_roll(chunk, 17)
        if roll >= 0.34:
            return

        x = 5 + (mixed & 0x7) % 6
        z = 5 + ((mixed >> 5) & 0x7) % 6
        base_y = self._find_ground_surface(chunk, x, z)
        if base_y is None or base_y <= SEA_LEVEL + 1 or base_y > 78:
            return
        surface = chunk.get_block(x, base_y, z)
        if surface not in (BLOCK_GRASS, BLOCK_SAND, BLOCK_STONE, BLOCK_COBBLESTONE):
            return

        biome = self._get_biome(chunk.cx * CHUNK_WIDTH + x, chunk.cz * CHUNK_DEPTH + z)
        builders = {
            BIOME_PLAINS: self._make_firefly_waymark,
            BIOME_FOREST: self._make_fungal_log,
            BIOME_HILLS: self._make_whisper_cairn,
            BIOME_MOUNTAINS: self._make_frost_crystals,
            BIOME_DESERT: self._make_buried_sun_ribs,
        }
        builders[biome](chunk, x, base_y, z, mixed)

    @staticmethod
    def _put_above(chunk, x, y, z, block_type):
        if 1 <= x < CHUNK_WIDTH - 1 and 1 <= z < CHUNK_DEPTH - 1 and 0 < y < CHUNK_HEIGHT:
            if chunk.get_block(x, y, z) == BLOCK_AIR:
                chunk.set_block(x, y, z, block_type)

    def _make_firefly_waymark(self, chunk, x, base_y, z, mixed=0):
        """Plains: a low moonstone compass surrounded by warm firefly posts."""
        for dx, dz in ((0, 0), (-2, 0), (2, 0), (0, -2), (0, 2)):
            py = self._find_ground_surface(chunk, x + dx, z + dz)
            if py is None:
                continue
            self._put_above(chunk, x + dx, py + 1, z + dz, BLOCK_MOONSTONE)
            if dx or dz:
                self._put_above(chunk, x + dx, py + 2, z + dz, BLOCK_LUMINOUS_BRICK)
        self._put_above(chunk, x, base_y + 2, z, BLOCK_RUNE_STONE)
        self._put_above(chunk, x, base_y + 3, z, BLOCK_ARCANE_CRYSTAL)

    def _make_fungal_log(self, chunk, x, base_y, z, mixed=0):
        """Forest: a fallen blackwood trunk colonised by luminous mushrooms."""
        along_x = bool(mixed & 0x100)
        for offset in range(-2, 3):
            px = x + offset if along_x else x
            pz = z if along_x else z + offset
            py = self._find_ground_surface(chunk, px, pz)
            if py is not None:
                self._put_above(chunk, px, py + 1, pz, BLOCK_DARK_WOOD)
        mushroom_offsets = ((-2, -1), (-1, 1), (1, -1), (2, 1))
        for index, (dx, dz) in enumerate(mushroom_offsets):
            py = self._find_ground_surface(chunk, x + dx, z + dz)
            if py is None:
                continue
            self._put_above(chunk, x + dx, py + 1, z + dz, BLOCK_RUNE_STONE)
            if index % 2 == 0:
                self._put_above(chunk, x + dx, py + 2, z + dz, BLOCK_LUMINOUS_BRICK)
        self._put_above(chunk, x, base_y + 2, z, BLOCK_ARCANE_CRYSTAL)

    def _make_whisper_cairn(self, chunk, x, base_y, z, mixed=0):
        """Hills: an offset stack whose runes appear to lean into the wind."""
        for dx, dz in ((0, 0), (-1, 0), (1, 0), (0, 1)):
            py = self._find_ground_surface(chunk, x + dx, z + dz)
            if py is not None:
                self._put_above(chunk, x + dx, py + 1, z + dz, BLOCK_COBBLESTONE)
        for dy, dx in ((2, 0), (3, 0), (4, 1)):
            self._put_above(chunk, x + dx, base_y + dy, z, BLOCK_RUNE_STONE)
        self._put_above(chunk, x + 1, base_y + 5, z, BLOCK_LUMINOUS_BRICK)

    def _make_frost_crystals(self, chunk, x, base_y, z, mixed=0):
        """Mountains: a compact family of cold crystals emerging from obsidian."""
        for index, (dx, dz, height) in enumerate(((-1, 0, 3), (1, 1, 2), (0, -1, 4))):
            py = self._find_ground_surface(chunk, x + dx, z + dz)
            if py is None:
                continue
            self._put_above(chunk, x + dx, py + 1, z + dz, BLOCK_OBSIDIAN)
            for dy in range(2, height + 2):
                block = BLOCK_ARCANE_CRYSTAL if dy > 2 or index == 2 else BLOCK_MOONSTONE
                self._put_above(chunk, x + dx, py + dy, z + dz, block)

    def _make_buried_sun_ribs(self, chunk, x, base_y, z, mixed=0):
        """Desert: eroded rune ribs framing a single ember of the buried city."""
        for dx in (-2, 0, 2):
            py = self._find_ground_surface(chunk, x + dx, z)
            if py is None:
                continue
            self._put_above(chunk, x + dx, py + 1, z, BLOCK_OBSIDIAN)
            self._put_above(chunk, x + dx, py + 2, z, BLOCK_RUNE_STONE)
            if dx:
                self._put_above(chunk, x + dx, py + 3, z, BLOCK_MOONSTONE)
        self._put_above(chunk, x, base_y + 3, z, BLOCK_LUMINOUS_BRICK)
        self._put_above(chunk, x, base_y + 4, z, BLOCK_ARCANE_CRYSTAL)

    def _place_architectural_accent(self, chunk):
        """Place a navigable mid-scale ruin in otherwise ordinary chunks."""
        landmark_roll, _ = self._chunk_roll(chunk)
        micro_roll, _ = self._chunk_roll(chunk, 17)
        if landmark_roll < 0.090 or micro_roll < 0.34:
            return

        roll, mixed = self._chunk_roll(chunk, 43)
        if roll >= 0.24:
            return
        x = 8
        z = 8
        base_y = self._find_ground_surface(chunk, x, z)
        if base_y is None or base_y <= SEA_LEVEL + 1 or base_y > 76:
            return
        biome = self._get_biome(chunk.cx * CHUNK_WIDTH + x, chunk.cz * CHUNK_DEPTH + z)
        self._architectural_accent_builder(biome)(chunk, x, base_y, z, mixed)

    def _architectural_accent_builder(self, biome):
        return {
            BIOME_PLAINS: self._make_lantern_path,
            BIOME_FOREST: self._make_living_arch,
            BIOME_HILLS: self._make_wind_road,
            BIOME_MOUNTAINS: self._make_frost_watch,
            BIOME_DESERT: self._make_sun_colonnade,
        }[biome]

    @staticmethod
    def _accent_point(x, z, along_x, forward=0, side=0):
        if along_x:
            return x + forward, z + side
        return x + side, z + forward

    def _accent_surfaces(self, chunk, points):
        return {
            point: self._find_ground_surface(chunk, point[0], point[1])
            for point in points
            if 1 < point[0] < CHUNK_WIDTH - 2 and 1 < point[1] < CHUNK_DEPTH - 2
        }

    @staticmethod
    def _clear_accent_air(chunk, x, ground_y, z, height=5):
        if ground_y is None:
            return
        for y in range(ground_y + 1, min(CHUNK_HEIGHT, ground_y + height + 1)):
            chunk.set_block(x, y, z, BLOCK_AIR)
            chunk.set_metadata(x, y, z, 0)

    def _lay_accent_path(self, chunk, x, z, along_x, material, mixed=0):
        points = [self._accent_point(x, z, along_x, forward=offset) for offset in range(-4, 5)]
        surfaces = self._accent_surfaces(chunk, points)
        for index, point in enumerate(points):
            py = surfaces.get(point)
            if py is None or py <= SEA_LEVEL:
                continue
            self._clear_accent_air(chunk, point[0], py, point[1], 3)
            tile = BLOCK_MOONSTONE if (index + mixed) % 3 == 0 else material
            self._foundation(chunk, point[0], py, point[1], tile)
        return surfaces

    def _make_lantern_path(self, chunk, x, base_y, z, mixed=0):
        """Plains: a moonstone road framed by warm wayfinding lanterns."""
        along_x = bool(mixed & 1)
        self._lay_accent_path(chunk, x, z, along_x, BLOCK_RUNE_STONE, mixed)
        posts = [
            self._accent_point(x, z, along_x, forward=forward, side=side)
            for forward, side in ((-3, -2), (-3, 2), (3, -2), (3, 2))
        ]
        surfaces = self._accent_surfaces(chunk, posts)
        for index, point in enumerate(posts):
            py = surfaces.get(point)
            if py is None:
                continue
            self._clear_accent_air(chunk, point[0], py, point[1], 4)
            self._foundation(chunk, point[0], py, point[1], BLOCK_MOONSTONE)
            for dy in range(1, 4):
                chunk.set_block(point[0], py + dy, point[1], BLOCK_DARK_WOOD)
            chunk.set_block(point[0], py + 4, point[1], BLOCK_LUMINOUS_BRICK)
            if index == (mixed >> 2) % len(posts):
                chunk.set_block(point[0], py + 5, point[1], BLOCK_ARCANE_CRYSTAL)

    def _make_living_arch(self, chunk, x, base_y, z, mixed=0):
        """Forest: a blackwood arch whose luminous roots preserve an old road."""
        along_x = bool(mixed & 1)
        self._lay_accent_path(chunk, x, z, along_x, BLOCK_RUNE_STONE, mixed)
        columns = [self._accent_point(x, z, along_x, side=side) for side in (-2, 2)]
        surfaces = self._accent_surfaces(chunk, columns)
        valid = [(point, surfaces.get(point)) for point in columns if surfaces.get(point) is not None]
        if len(valid) < 2:
            return
        crown_y = max(py for _, py in valid) + 6
        for index, (point, py) in enumerate(valid):
            self._clear_accent_air(chunk, point[0], py, point[1], crown_y - py + 2)
            self._foundation(chunk, point[0], py, point[1], BLOCK_RUNE_STONE)
            for y in range(py + 1, crown_y):
                block = BLOCK_LUMINOUS_BRICK if y == crown_y - 2 else BLOCK_DARK_WOOD
                chunk.set_block(point[0], y, point[1], block)
            leaf_point = self._accent_point(x, z, along_x, side=-3 if index == 0 else 3)
            chunk.set_block(leaf_point[0], crown_y, leaf_point[1], BLOCK_LEAVES)
        for side in range(-2, 3):
            point = self._accent_point(x, z, along_x, side=side)
            chunk.set_block(point[0], crown_y, point[1], BLOCK_DARK_WOOD if side else BLOCK_RUNE_STONE)
            if side in (-1, 1):
                chunk.set_block(point[0], crown_y + 1, point[1], BLOCK_LEAVES)
        chunk.set_block(x, crown_y + 1, z, BLOCK_ARCANE_CRYSTAL)

    def _make_wind_road(self, chunk, x, base_y, z, mixed=0):
        """Hills: a stepped road with broken rune parapets and a wind beacon."""
        along_x = bool(mixed & 1)
        path_surfaces = self._lay_accent_path(chunk, x, z, along_x, BLOCK_COBBLESTONE, mixed)
        parapets = [
            self._accent_point(x, z, along_x, forward=forward, side=side)
            for forward in (-4, -2, 0, 2, 4)
            for side in (-2, 2)
        ]
        surfaces = self._accent_surfaces(chunk, parapets)
        for index, point in enumerate(parapets):
            py = surfaces.get(point)
            if py is None:
                continue
            height = 1 + ((index + (mixed >> 3)) % 3)
            self._foundation(chunk, point[0], py, point[1], BLOCK_COBBLESTONE)
            for dy in range(1, height + 1):
                chunk.set_block(point[0], py + dy, point[1], BLOCK_RUNE_STONE)
            if height == 3:
                chunk.set_block(point[0], py + 4, point[1], BLOCK_LUMINOUS_BRICK)
        center_y = path_surfaces.get((x, z), base_y)
        beacon = self._accent_point(x, z, along_x, side=3)
        beacon_y = self._find_ground_surface(chunk, beacon[0], beacon[1])
        if beacon_y is not None:
            for dy in range(1, 6):
                chunk.set_block(beacon[0], beacon_y + dy, beacon[1], BLOCK_MOONSTONE if dy % 2 else BLOCK_RUNE_STONE)
            chunk.set_block(beacon[0], beacon_y + 6, beacon[1], BLOCK_ARCANE_CRYSTAL)

    def _make_frost_watch(self, chunk, x, base_y, z, mixed=0):
        """Mountains: an obsidian gate carrying a high cold crystal signal."""
        along_x = bool(mixed & 1)
        self._lay_accent_path(chunk, x, z, along_x, BLOCK_OBSIDIAN, mixed)
        columns = [self._accent_point(x, z, along_x, side=side) for side in (-2, 2)]
        surfaces = self._accent_surfaces(chunk, columns)
        valid = [(point, surfaces.get(point)) for point in columns if surfaces.get(point) is not None]
        if len(valid) < 2:
            return
        crown_y = max(py for _, py in valid) + 7
        for point, py in valid:
            self._clear_accent_air(chunk, point[0], py, point[1], crown_y - py + 2)
            self._foundation(chunk, point[0], py, point[1], BLOCK_OBSIDIAN)
            for y in range(py + 1, crown_y):
                block = BLOCK_MOONSTONE if (y - py) % 3 == 0 else BLOCK_OBSIDIAN
                chunk.set_block(point[0], y, point[1], block)
            chunk.set_block(point[0], crown_y, point[1], BLOCK_LUMINOUS_BRICK)
        for side in range(-2, 3):
            point = self._accent_point(x, z, along_x, side=side)
            chunk.set_block(point[0], crown_y, point[1], BLOCK_RUNE_STONE)
        for dy in range(1, 4):
            chunk.set_block(x, crown_y + dy, z, BLOCK_ARCANE_CRYSTAL)

    def _make_sun_colonnade(self, chunk, x, base_y, z, mixed=0):
        """Desert: paired moonstone columns reveal a buried processional road."""
        along_x = bool(mixed & 1)
        self._lay_accent_path(chunk, x, z, along_x, BLOCK_SAND, mixed)
        columns = [
            self._accent_point(x, z, along_x, forward=forward, side=side)
            for forward in (-3, 0, 3)
            for side in (-2, 2)
        ]
        surfaces = self._accent_surfaces(chunk, columns)
        for index, point in enumerate(columns):
            py = surfaces.get(point)
            if py is None:
                continue
            height = 3 + ((mixed >> (index % 8)) & 0x3)
            height = min(height, 5)
            self._clear_accent_air(chunk, point[0], py, point[1], height + 1)
            self._foundation(chunk, point[0], py, point[1], BLOCK_OBSIDIAN)
            for dy in range(1, height + 1):
                block = BLOCK_RUNE_STONE if dy in (2, height) else BLOCK_MOONSTONE
                chunk.set_block(point[0], py + dy, point[1], block)
            if height >= 4:
                chunk.set_block(point[0], py + height + 1, point[1], BLOCK_LUMINOUS_BRICK)
        center_y = self._find_ground_surface(chunk, x, z)
        if center_y is not None:
            side_point = self._accent_point(x, z, along_x, forward=1, side=3)
            side_y = self._find_ground_surface(chunk, side_point[0], side_point[1])
            if side_y is not None:
                chunk.set_block(side_point[0], side_y + 1, side_point[1], BLOCK_LUMINOUS_BRICK)
                chunk.set_block(side_point[0], side_y + 2, side_point[1], BLOCK_ARCANE_CRYSTAL)

    def _vista_region_anchor(self, region_x, region_z):
        """Return a deterministic regional citadel descriptor or None."""
        cache_key = (region_x, region_z)
        if cache_key in self._vista_anchor_cache:
            return self._vista_anchor_cache[cache_key]
        mixed = (
            region_x * 374761393
            + region_z * 668265263
            + self.seed * 2246822519
            + 71 * 3266489917
        ) & 0xFFFFFFFF
        mixed = ((mixed ^ (mixed >> 13)) * 1274126177) & 0xFFFFFFFF
        mixed ^= mixed >> 16
        if mixed / 0xFFFFFFFF >= 0.34:
            self._vista_anchor_cache[cache_key] = None
            return None

        anchor_x = region_x * VISTA_REGION_SIZE + VISTA_REGION_SIZE // 2 + (((mixed >> 8) & 31) - 15)
        anchor_z = region_z * VISTA_REGION_SIZE + VISTA_REGION_SIZE // 2 + (((mixed >> 16) & 31) - 15)
        sample_offsets = tuple(
            (dx, dz)
            for dx in range(-VISTA_RADIUS, VISTA_RADIUS + 1, 6)
            for dz in range(-VISTA_RADIUS, VISTA_RADIUS + 1, 6)
        )
        heights = [self._get_height_and_biome(anchor_x + dx, anchor_z + dz)[0] for dx, dz in sample_offsets]
        base_y = max(heights) + 2
        if base_y <= SEA_LEVEL + 1 or base_y > 88 or max(heights) - min(heights) > 28:
            self._vista_anchor_cache[cache_key] = None
            return None
        anchor = {
            "x": anchor_x,
            "z": anchor_z,
            "base_y": base_y,
            "biome": self._get_biome(anchor_x, anchor_z),
            "mixed": mixed,
            "region_x": region_x,
            "region_z": region_z,
        }
        self._vista_anchor_cache[cache_key] = anchor
        return anchor

    def _vista_anchors_for_chunk(self, chunk):
        min_wx = chunk.cx * CHUNK_WIDTH
        min_wz = chunk.cz * CHUNK_DEPTH
        max_wx = min_wx + CHUNK_WIDTH - 1
        max_wz = min_wz + CHUNK_DEPTH - 1
        min_region_x = (min_wx - VISTA_RADIUS) // VISTA_REGION_SIZE
        max_region_x = (max_wx + VISTA_RADIUS) // VISTA_REGION_SIZE
        min_region_z = (min_wz - VISTA_RADIUS) // VISTA_REGION_SIZE
        max_region_z = (max_wz + VISTA_RADIUS) // VISTA_REGION_SIZE
        anchors = []
        for region_x in range(min_region_x, max_region_x + 1):
            for region_z in range(min_region_z, max_region_z + 1):
                anchor = self._vista_region_anchor(region_x, region_z)
                if anchor is None:
                    continue
                if anchor["x"] + VISTA_RADIUS < min_wx or anchor["x"] - VISTA_RADIUS > max_wx:
                    continue
                if anchor["z"] + VISTA_RADIUS < min_wz or anchor["z"] - VISTA_RADIUS > max_wz:
                    continue
                anchors.append(anchor)
        return anchors

    def _place_vista_citadels(self, chunk):
        for anchor in self._vista_anchors_for_chunk(chunk):
            self._make_vista_fragment(chunk, anchor)

    @staticmethod
    def _vista_palette(biome):
        return {
            BIOME_PLAINS: {
                "wall": BLOCK_RUNE_STONE, "trim": BLOCK_MOONSTONE,
                "floor": BLOCK_COBBLESTONE, "roof": BLOCK_DARK_WOOD, "foundation": BLOCK_STONE,
            },
            BIOME_FOREST: {
                "wall": BLOCK_DARK_WOOD, "trim": BLOCK_RUNE_STONE,
                "floor": BLOCK_RUNE_STONE, "roof": BLOCK_LEAVES, "foundation": BLOCK_STONE,
            },
            BIOME_HILLS: {
                "wall": BLOCK_COBBLESTONE, "trim": BLOCK_RUNE_STONE,
                "floor": BLOCK_MOONSTONE, "roof": BLOCK_DARK_WOOD, "foundation": BLOCK_STONE,
            },
            BIOME_MOUNTAINS: {
                "wall": BLOCK_OBSIDIAN, "trim": BLOCK_MOONSTONE,
                "floor": BLOCK_RUNE_STONE, "roof": BLOCK_OBSIDIAN, "foundation": BLOCK_STONE,
            },
            BIOME_DESERT: {
                "wall": BLOCK_MOONSTONE, "trim": BLOCK_RUNE_STONE,
                "floor": BLOCK_SAND, "roof": BLOCK_OBSIDIAN, "foundation": BLOCK_SAND,
            },
        }[biome]

    def _make_vista_fragment(self, chunk, anchor):
        """Build only the current chunk's slice of a regional citadel."""
        palette = self._vista_palette(anchor["biome"])
        base_y = anchor["base_y"]
        keep_height = {
            BIOME_PLAINS: 14,
            BIOME_FOREST: 16,
            BIOME_HILLS: 15,
            BIOME_MOUNTAINS: 18,
            BIOME_DESERT: 15,
        }[anchor["biome"]]
        tower_height = keep_height - 3
        wall_height = 4
        top_y = min(CHUNK_HEIGHT - 2, base_y + keep_height + 5)
        min_wx = chunk.cx * CHUNK_WIDTH
        min_wz = chunk.cz * CHUNK_DEPTH
        lanterns = {
            (-17, -3), (-17, 3), (17, -3), (17, 3),
            (-3, -17), (3, -17), (-3, 17), (3, 17),
        }
        tower_centers = ((-10, -10), (10, -10), (-10, 10), (10, 10))

        for local_x in range(CHUNK_WIDTH):
            for local_z in range(CHUNK_DEPTH):
                wx = min_wx + local_x
                wz = min_wz + local_z
                dx = wx - anchor["x"]
                dz = wz - anchor["z"]
                edge = max(abs(dx), abs(dz))
                inside = edge <= 14
                approach = (
                    (abs(dx) <= 1 and abs(dz) <= VISTA_RADIUS)
                    or (abs(dz) <= 1 and abs(dx) <= VISTA_RADIUS)
                )
                is_lantern = (dx, dz) in lanterns
                if not inside and not approach and not is_lantern:
                    continue

                ground_y = self._get_height_and_biome(wx, wz)[0]
                for y in range(ground_y + 1, top_y + 1):
                    chunk.set_block(local_x, y, local_z, BLOCK_AIR)
                    chunk.set_metadata(local_x, y, local_z, 0)

                outer_wall = edge == 14
                keep_edge = max(abs(dx), abs(dz)) == 4
                keep_inside = max(abs(dx), abs(dz)) < 4
                tower = None
                for tower_x, tower_z in tower_centers:
                    tower_edge = max(abs(dx - tower_x), abs(dz - tower_z))
                    if tower_edge <= 2:
                        tower = (tower_x, tower_z, tower_edge)
                        break
                structural_support = outer_wall or keep_edge or tower is not None or is_lantern
                support_bottom = ground_y + 1 if structural_support or (dx % 5 == 0 and dz % 5 == 0) else max(ground_y + 1, base_y - 2)
                for y in range(support_bottom, base_y):
                    chunk.set_block(local_x, y, local_z, palette["foundation"])

                floor_block = palette["trim"] if (wx + wz + anchor["mixed"]) % 7 == 0 else palette["floor"]
                chunk.set_block(local_x, base_y, local_z, floor_block)

                if is_lantern:
                    for rel_y in range(1, 4):
                        chunk.set_block(local_x, base_y + rel_y, local_z, BLOCK_DARK_WOOD)
                    chunk.set_block(local_x, base_y + 4, local_z, BLOCK_LUMINOUS_BRICK)
                    continue

                if outer_wall:
                    gate = (
                        (abs(dx) == 14 and abs(dz) <= 2)
                        or (abs(dz) == 14 and abs(dx) <= 2)
                    )
                    for rel_y in range(1, wall_height + 1):
                        if gate and rel_y < wall_height:
                            continue
                        block = palette["trim"] if rel_y == wall_height else palette["wall"]
                        if not gate and rel_y == 2 and (wx * 3 + wz) % 11 == 0:
                            block = BLOCK_LUMINOUS_BRICK
                        chunk.set_block(local_x, base_y + rel_y, local_z, block)
                    if not gate and (wx + wz) % 2 == 0:
                        chunk.set_block(local_x, base_y + wall_height + 1, local_z, palette["trim"])

                if tower is not None:
                    tower_x, tower_z, tower_edge = tower
                    if tower_edge == 2:
                        for rel_y in range(1, tower_height):
                            window = rel_y in (4, 8) and (wx + wz + rel_y) % 4 == 0
                            block = BLOCK_LUMINOUS_BRICK if window else palette["wall"]
                            chunk.set_block(local_x, base_y + rel_y, local_z, block)
                    chunk.set_block(local_x, base_y + tower_height, local_z, palette["roof"])
                    if tower_edge == 2 and (wx + wz) % 2 == 0:
                        chunk.set_block(local_x, base_y + tower_height + 1, local_z, palette["trim"])
                    if dx == tower_x and dz == tower_z:
                        chunk.set_block(local_x, base_y + tower_height + 1, local_z, BLOCK_LUMINOUS_BRICK)
                        chunk.set_block(local_x, base_y + tower_height + 2, local_z, BLOCK_ARCANE_CRYSTAL)

                if keep_edge:
                    doorway = (
                        (abs(dx) == 4 and abs(dz) <= 1)
                        or (abs(dz) == 4 and abs(dx) <= 1)
                    )
                    for rel_y in range(1, keep_height + 1):
                        if doorway and rel_y <= 3:
                            continue
                        window = rel_y in (6, 10) and (wx + wz) % 3 == 0
                        block = BLOCK_LUMINOUS_BRICK if window else palette["wall"]
                        if rel_y in (4, keep_height):
                            block = palette["trim"]
                        chunk.set_block(local_x, base_y + rel_y, local_z, block)
                elif keep_inside:
                    chunk.set_block(local_x, base_y + keep_height, local_z, palette["roof"])

                if max(abs(dx), abs(dz)) == 5 and abs(dx) == abs(dz):
                    for rel_y in range(1, min(9, keep_height)):
                        chunk.set_block(local_x, base_y + rel_y, local_z, palette["trim"])
                    chunk.set_block(local_x, base_y + min(9, keep_height), local_z, BLOCK_LUMINOUS_BRICK)

                if dx == 0 and dz == 0:
                    chunk.set_block(local_x, base_y + keep_height + 1, local_z, BLOCK_LUMINOUS_BRICK)
                    for rel_y in range(keep_height + 2, keep_height + 6):
                        chunk.set_block(local_x, base_y + rel_y, local_z, BLOCK_ARCANE_CRYSTAL)

    def _place_landmark(self, chunk):
        """Place a deterministic rare landmark without crossing chunk borders."""
        roll, mixed = self._chunk_roll(chunk)
        if roll >= 0.090:
            return

        base_y = self._landmark_base_y(chunk)
        if base_y is None or base_y <= SEA_LEVEL + 1 or base_y > 74:
            return
        biome = self._get_biome(chunk.cx * CHUNK_WIDTH + 8, chunk.cz * CHUNK_DEPTH + 8)
        self._clear_landmark_space(chunk, base_y)

        builder = self._landmark_builder(biome, roll, mixed)
        builder(chunk, base_y)

    def _landmark_builder(self, biome, roll, mixed):
        """Return a biome-specific landmark builder for a deterministic roll."""
        # Crystal groves remain a rare shared wonder, while the more common
        # monuments give every biome a recognisable architectural silhouette.
        if roll < 0.024 and biome in (BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS):
            return self._make_crystal_grove
        if biome == BIOME_FOREST:
            return self._make_verdant_sanctum
        if biome == BIOME_DESERT:
            return self._make_sun_gate
        if biome == BIOME_MOUNTAINS:
            return self._make_storm_beacon
        if biome == BIOME_HILLS:
            return self._make_wind_cairn
        if roll < 0.055:
            return self._make_waystone_circle
        if mixed & 1:
            return lambda chunk, base_y: self._make_ancient_arch(chunk, base_y, 1)
        return self._make_skyforge_spire

    def _landmark_base_y(self, chunk):
        heights = []
        for x, z in ((5, 5), (8, 5), (11, 5), (5, 8), (8, 8), (11, 8), (5, 11), (8, 11), (11, 11)):
            y = self._find_ground_surface(chunk, x, z)
            if y is not None:
                heights.append(y)
        if len(heights) < 6:
            return None
        heights.sort()
        return heights[len(heights) // 2]

    @staticmethod
    def _find_ground_surface(chunk, x, z):
        for y in range(78, 0, -1):
            block = chunk.get_block(x, y, z)
            if block not in (BLOCK_AIR, BLOCK_WATER, BLOCK_WOOD, BLOCK_LEAVES, BLOCK_DARK_WOOD):
                return y
        return None

    @staticmethod
    def _clear_landmark_space(chunk, base_y):
        for x in range(3, 14):
            for z in range(3, 14):
                for y in range(base_y + 1, min(base_y + 13, CHUNK_HEIGHT)):
                    chunk.set_block(x, y, z, BLOCK_AIR)
                    chunk.set_metadata(x, y, z, 0)

    @staticmethod
    def _foundation(chunk, x, base_y, z, block_type):
        chunk.set_block(x, base_y, z, block_type)
        for y in range(base_y - 1, max(0, base_y - 4), -1):
            if chunk.get_block(x, y, z) in (BLOCK_AIR, BLOCK_WATER):
                chunk.set_block(x, y, z, BLOCK_STONE)

    def _make_crystal_grove(self, chunk, base_y):
        """Obsidian garden with an asymmetric family of arcane crystals."""
        clusters = ((8, 8, 6), (5, 7, 3), (11, 9, 4), (7, 11, 2), (10, 5, 2))
        for x, z, height in clusters:
            self._foundation(chunk, x, base_y, z, BLOCK_OBSIDIAN)
            chunk.set_block(x, base_y + 1, z, BLOCK_OBSIDIAN)
            for dy in range(2, height + 1):
                chunk.set_block(x, base_y + dy, z, BLOCK_ARCANE_CRYSTAL)
            if height >= 4:
                chunk.set_block(x + 1, base_y + 2, z, BLOCK_ARCANE_CRYSTAL)
                chunk.set_block(x, base_y + 2, z + 1, BLOCK_ARCANE_CRYSTAL)
        for x in range(4, 13):
            for z in range(4, 13):
                if (x - 8) ** 2 + (z - 8) ** 2 <= 17 and (x + z) % 3 == 0:
                    self._foundation(chunk, x, base_y, z, BLOCK_RUNE_STONE)

    def _make_runic_shrine(self, chunk, base_y):
        """Circular moonstone shrine with four lit obelisks."""
        for x in range(4, 13):
            for z in range(4, 13):
                distance = (x - 8) ** 2 + (z - 8) ** 2
                if distance <= 17:
                    block = BLOCK_MOONSTONE if distance < 9 else BLOCK_RUNE_STONE
                    self._foundation(chunk, x, base_y, z, block)
        chunk.set_block(8, base_y + 1, 8, BLOCK_OBSIDIAN)
        chunk.set_block(8, base_y + 2, 8, BLOCK_ARCANE_CRYSTAL)
        for x, z in ((4, 4), (12, 4), (4, 12), (12, 12)):
            for dy in range(1, 4):
                chunk.set_block(x, base_y + dy, z, BLOCK_RUNE_STONE)
            chunk.set_block(x, base_y + 4, z, BLOCK_LUMINOUS_BRICK)

    def _make_ancient_arch(self, chunk, base_y, rotate):
        """Weathered runic arch that gives the landscape a readable silhouette."""
        if rotate:
            columns = ((8, 5), (8, 11))
            beam = [(8, z) for z in range(4, 13)]
        else:
            columns = ((5, 8), (11, 8))
            beam = [(x, 8) for x in range(4, 13)]
        for x, z in columns:
            self._foundation(chunk, x, base_y, z, BLOCK_OBSIDIAN)
            for dy in range(1, 7):
                block = BLOCK_LUMINOUS_BRICK if dy in (2, 5) else BLOCK_RUNE_STONE
                chunk.set_block(x, base_y + dy, z, block)
        for x, z in beam:
            chunk.set_block(x, base_y + 7, z, BLOCK_DARK_WOOD)
        chunk.set_block(8, base_y + 8, 8, BLOCK_ARCANE_CRYSTAL)

    def _make_skyforge_spire(self, chunk, base_y):
        """Tall landmark with a readable crown, buttresses and an arcane beacon."""
        for x in range(4, 13):
            for z in range(4, 13):
                distance = (x - 8) ** 2 + (z - 8) ** 2
                if distance <= 18:
                    block = BLOCK_RUNE_STONE if distance >= 10 else BLOCK_MOONSTONE
                    self._foundation(chunk, x, base_y, z, block)

        for x, z in ((5, 5), (11, 5), (5, 11), (11, 11)):
            for dy in range(1, 5):
                chunk.set_block(x, base_y + dy, z, BLOCK_OBSIDIAN if dy == 1 else BLOCK_RUNE_STONE)
            chunk.set_block(x, base_y + 5, z, BLOCK_LUMINOUS_BRICK)

        for dy in range(1, 10):
            for x, z in ((7, 7), (8, 7), (7, 8), (8, 8)):
                block = BLOCK_DARK_WOOD if dy in (4, 7) else BLOCK_RUNE_STONE
                chunk.set_block(x, base_y + dy, z, block)
        for x, z in ((6, 7), (9, 7), (7, 6), (7, 9), (6, 8), (9, 8), (8, 6), (8, 9)):
            chunk.set_block(x, base_y + 9, z, BLOCK_MOONSTONE)
        for x, z in ((5, 7), (10, 7), (7, 5), (7, 10), (5, 8), (10, 8), (8, 5), (8, 10)):
            chunk.set_block(x, base_y + 10, z, BLOCK_LUMINOUS_BRICK)
        for x, z in ((7, 7), (8, 7), (7, 8), (8, 8)):
            chunk.set_block(x, base_y + 10, z, BLOCK_OBSIDIAN)
        chunk.set_block(7, base_y + 11, 7, BLOCK_ARCANE_CRYSTAL)
        chunk.set_block(8, base_y + 11, 8, BLOCK_ARCANE_CRYSTAL)
        chunk.set_block(8, base_y + 12, 8, BLOCK_ARCANE_CRYSTAL)

    def _make_waystone_circle(self, chunk, base_y):
        """Open plains landmark: a low ritual ring around a luminous waystone."""
        ring = (
            (8, 3), (5, 4), (11, 4), (4, 6), (12, 6),
            (3, 8), (13, 8), (4, 10), (12, 10), (5, 12),
            (11, 12), (8, 13),
        )
        for index, (x, z) in enumerate(ring):
            self._foundation(chunk, x, base_y, z, BLOCK_MOONSTONE)
            height = 2 if index % 3 else 3
            for dy in range(1, height + 1):
                chunk.set_block(x, base_y + dy, z, BLOCK_RUNE_STONE)
            if index % 3 == 0:
                chunk.set_block(x, base_y + height + 1, z, BLOCK_LUMINOUS_BRICK)
        for x in range(6, 11):
            for z in range(6, 11):
                if (x - 8) ** 2 + (z - 8) ** 2 <= 5:
                    self._foundation(chunk, x, base_y, z, BLOCK_RUNE_STONE)
        for dy in range(1, 6):
            chunk.set_block(8, base_y + dy, 8, BLOCK_MOONSTONE if dy < 4 else BLOCK_OBSIDIAN)
        chunk.set_block(8, base_y + 6, 8, BLOCK_ARCANE_CRYSTAL)

    def _make_verdant_sanctum(self, chunk, base_y):
        """Forest landmark: living columns, a leaf vault and glowing fruit."""
        for x in range(4, 13):
            for z in range(4, 13):
                distance = (x - 8) ** 2 + (z - 8) ** 2
                if 8 <= distance <= 18 or distance <= 3:
                    self._foundation(chunk, x, base_y, z, BLOCK_RUNE_STONE)
        trunks = ((5, 5), (11, 5), (5, 11), (11, 11))
        for index, (x, z) in enumerate(trunks):
            for dy in range(1, 7):
                chunk.set_block(x, base_y + dy, z, BLOCK_DARK_WOOD)
            for dx in range(-2, 3):
                for dz in range(-2, 3):
                    if abs(dx) + abs(dz) <= 3:
                        chunk.set_block(x + dx, base_y + 7 + ((dx + dz + index) & 1), z + dz, BLOCK_LEAVES)
            chunk.set_block(x, base_y + 5, z, BLOCK_LUMINOUS_BRICK)
        for x in range(6, 11):
            chunk.set_block(x, base_y + 8, 8, BLOCK_DARK_WOOD)
        for z in range(6, 11):
            chunk.set_block(8, base_y + 8, z, BLOCK_DARK_WOOD)
        chunk.set_block(8, base_y + 1, 8, BLOCK_OBSIDIAN)
        for dy in range(2, 6):
            chunk.set_block(8, base_y + dy, 8, BLOCK_ARCANE_CRYSTAL)

    def _make_wind_cairn(self, chunk, base_y):
        """Hills landmark: a stepped spiral cairn crowned by a wind crystal."""
        spiral = (
            (5, 5), (6, 5), (7, 5), (8, 5), (9, 5), (10, 5),
            (11, 5), (11, 6), (11, 7), (11, 8), (11, 9), (11, 10),
            (11, 11), (10, 11), (9, 11), (8, 11), (7, 11), (6, 11),
            (5, 11), (5, 10), (5, 9), (5, 8), (5, 7), (6, 7),
            (7, 7), (8, 7), (9, 7), (9, 8), (9, 9), (8, 9), (7, 9),
        )
        for index, (x, z) in enumerate(spiral):
            height = 1 + index // 7
            self._foundation(chunk, x, base_y, z, BLOCK_COBBLESTONE)
            for dy in range(1, height + 1):
                block = BLOCK_LUMINOUS_BRICK if index % 9 == 0 and dy == height else BLOCK_RUNE_STONE
                chunk.set_block(x, base_y + dy, z, block)
        for dy in range(1, 8):
            chunk.set_block(8, base_y + dy, 8, BLOCK_MOONSTONE if dy % 3 else BLOCK_OBSIDIAN)
        chunk.set_block(8, base_y + 8, 8, BLOCK_ARCANE_CRYSTAL)

    def _make_storm_beacon(self, chunk, base_y):
        """Mountain landmark: an obsidian lightning fork with a crystal crown."""
        for x in range(4, 13):
            for z in range(4, 13):
                distance = (x - 8) ** 2 + (z - 8) ** 2
                if distance <= 18:
                    self._foundation(chunk, x, base_y, z, BLOCK_OBSIDIAN if distance >= 10 else BLOCK_RUNE_STONE)
        for x, z in ((6, 6), (10, 6), (6, 10), (10, 10)):
            for dy in range(1, 6):
                chunk.set_block(x, base_y + dy, z, BLOCK_OBSIDIAN if dy < 3 else BLOCK_RUNE_STONE)
            chunk.set_block(x, base_y + 6, z, BLOCK_LUMINOUS_BRICK)
        for dy in range(1, 11):
            chunk.set_block(8, base_y + dy, 8, BLOCK_OBSIDIAN if dy % 3 else BLOCK_MOONSTONE)
        for x, z in ((7, 8), (9, 8), (8, 7), (8, 9)):
            chunk.set_block(x, base_y + 8, z, BLOCK_RUNE_STONE)
            chunk.set_block(x, base_y + 9, z, BLOCK_ARCANE_CRYSTAL)
        chunk.set_block(8, base_y + 11, 8, BLOCK_ARCANE_CRYSTAL)
        chunk.set_block(8, base_y + 12, 8, BLOCK_ARCANE_CRYSTAL)

    def _make_sun_gate(self, chunk, base_y):
        """Desert landmark: twin rune pylons framing a radiant sun disc."""
        for x in range(3, 14):
            for z in range(6, 11):
                if (x + z) % 2 == 0:
                    self._foundation(chunk, x, base_y, z, BLOCK_SAND)
        for x in (5, 11):
            for z in (7, 9):
                for dy in range(1, 8):
                    block = BLOCK_RUNE_STONE if dy in (2, 5) else BLOCK_MOONSTONE
                    chunk.set_block(x, base_y + dy, z, block)
                chunk.set_block(x, base_y + 8, z, BLOCK_LUMINOUS_BRICK)
        for x in range(5, 12):
            chunk.set_block(x, base_y + 8, 8, BLOCK_OBSIDIAN)
        sun_disc = ((8, 9), (7, 10), (8, 10), (9, 10), (8, 11))
        for x, y in sun_disc:
            chunk.set_block(x, base_y + y - 1, 8, BLOCK_LUMINOUS_BRICK)
        chunk.set_block(8, base_y + 10, 7, BLOCK_ARCANE_CRYSTAL)

    def _find_surface(self, chunk, x, z):
        """Find the topmost solid non-water block Y in a column."""
        for y in range(CHUNK_HEIGHT - 1, -1, -1):
            block = chunk.get_block(x, y, z)
            if block != BLOCK_AIR and block != BLOCK_WATER:
                return y
        return None

    def _make_small_tree(self, chunk, x, base_y, z):
        """Bush/shrub: trunk 3, small round canopy."""
        trunk_height = 3
        if base_y + trunk_height + 2 >= CHUNK_HEIGHT:
            return
        for dy in range(trunk_height):
            chunk.set_block(x, base_y + dy, z, BLOCK_WOOD)
        # Compact round canopy (radius 1)
        canopy_y = base_y + trunk_height
        for dy in range(2):
            for dx in range(-1, 2):
                for dz in range(-1, 2):
                    if dy == 1 and abs(dx) + abs(dz) > 1:
                        continue
                    lx, ly, lz = x + dx, canopy_y + dy, z + dz
                    if 0 <= lx < CHUNK_WIDTH and 0 <= lz < CHUNK_DEPTH and ly < CHUNK_HEIGHT:
                        if chunk.get_block(lx, ly, lz) == BLOCK_AIR:
                            chunk.set_block(lx, ly, lz, BLOCK_LEAVES)

    def _make_tree(self, chunk, x, base_y, z):
        """Standard tree: trunk 5, spherical canopy radius 2."""
        trunk_height = 5
        if base_y + trunk_height + 3 >= CHUNK_HEIGHT:
            return
        for dy in range(trunk_height):
            chunk.set_block(x, base_y + dy, z, BLOCK_WOOD)
        # Spherical canopy
        canopy_y = base_y + trunk_height
        for dy in range(3):
            r = 2 if dy < 2 else 1
            for dx in range(-r, r + 1):
                for dz in range(-r, r + 1):
                    if dx * dx + dz * dz > r * r + 1:
                        continue
                    lx, ly, lz = x + dx, canopy_y + dy, z + dz
                    if 0 <= lx < CHUNK_WIDTH and 0 <= lz < CHUNK_DEPTH and ly < CHUNK_HEIGHT:
                        if chunk.get_block(lx, ly, lz) == BLOCK_AIR:
                            chunk.set_block(lx, ly, lz, BLOCK_LEAVES)

    def _make_tall_tree(self, chunk, x, base_y, z):
        """Tall conifer/spruce: trunk 7, tapered conical canopy."""
        trunk_height = 7
        if base_y + trunk_height + 5 >= CHUNK_HEIGHT:
            return
        for dy in range(trunk_height):
            chunk.set_block(x, base_y + dy, z, BLOCK_WOOD)
        # Conical canopy: starts wide, narrows to point
        canopy_y = base_y + trunk_height - 2  # leaves start partway up trunk
        layers = [(3, 0), (3, 1), (2, 2), (2, 3), (1, 4), (1, 5), (0, 6)]
        for radius, dy in layers:
            ly = canopy_y + dy
            if ly >= CHUNK_HEIGHT:
                break
            if radius == 0:
                # Top point: just leaves at trunk position
                if chunk.get_block(x, ly, z) == BLOCK_AIR:
                    chunk.set_block(x, ly, z, BLOCK_LEAVES)
                continue
            for dx in range(-radius, radius + 1):
                for dz in range(-radius, radius + 1):
                    if dx * dx + dz * dz > radius * radius + 1:
                        continue
                    lx, lz2 = x + dx, z + dz
                    if 0 <= lx < CHUNK_WIDTH and 0 <= lz2 < CHUNK_DEPTH:
                        if chunk.get_block(lx, ly, lz2) == BLOCK_AIR:
                            chunk.set_block(lx, ly, lz2, BLOCK_LEAVES)

    def _make_giant_tree(self, chunk, x, base_y, z):
        """Giant oak: trunk 10, wide flat canopy radius 4."""
        trunk_height = 10
        if base_y + trunk_height + 4 >= CHUNK_HEIGHT:
            return
        # Single-block trunk all the way
        for dy in range(trunk_height):
            chunk.set_block(x, base_y + dy, z, BLOCK_WOOD)
        # Wide flat canopy (like a big oak)
        canopy_y = base_y + trunk_height
        for dy in range(4):
            r = 4 if dy < 2 else 3 if dy < 3 else 1
            for dx in range(-r, r + 1):
                for dz in range(-r, r + 1):
                    if dx * dx + dz * dz > r * r + 1:
                        continue
                    lx, ly, lz = x + dx, canopy_y + dy, z + dz
                    if 0 <= lx < CHUNK_WIDTH and 0 <= lz < CHUNK_DEPTH and ly < CHUNK_HEIGHT:
                        if chunk.get_block(lx, ly, lz) == BLOCK_AIR:
                            chunk.set_block(lx, ly, lz, BLOCK_LEAVES)
