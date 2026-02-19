"""Procedural terrain generation with biome variety, caves, and floating islands using simplex noise."""

from server.config import (
    CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT,
    SEA_LEVEL, TERRAIN_BASE, TERRAIN_AMPLITUDE,
    BLOCK_AIR, BLOCK_GRASS, BLOCK_DIRT, BLOCK_STONE,
    BLOCK_WOOD, BLOCK_SAND, BLOCK_WATER, BLOCK_LEAVES,
    BLOCK_COBBLESTONE, BLOCK_DIAMOND,
    DIAMOND_SPAWN_CHANCE, DIAMOND_MAX_Y,
)
from server.noise import OpenSimplex

# Biome types
BIOME_PLAINS = 0
BIOME_FOREST = 1
BIOME_HILLS = 2
BIOME_MOUNTAINS = 3
BIOME_DESERT = 4


class TerrainGenerator:
    def __init__(self, seed):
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
