import unittest

from server.chunk import Chunk
from server.config import (
    BLOCK_ARCANE_CRYSTAL,
    BLOCK_GRASS,
    BLOCK_LUMINOUS_BRICK,
    BLOCK_MOONSTONE,
    BLOCK_OBSIDIAN,
    BLOCK_RUNE_STONE,
    CHUNK_WIDTH,
)
from server.terrain import (
    BIOME_DESERT,
    BIOME_FOREST,
    BIOME_HILLS,
    BIOME_MOUNTAINS,
    BIOME_PLAINS,
    TerrainGenerator,
)


class TerrainContentTests(unittest.TestCase):
    def test_seed_42_generates_nearby_crystal_grove(self):
        chunk = Chunk(-1, 0)
        TerrainGenerator(42).generate_chunk(chunk)
        self.assertGreaterEqual(chunk.blocks.count(BLOCK_ARCANE_CRYSTAL), 5)
        self.assertGreaterEqual(chunk.blocks.count(BLOCK_OBSIDIAN), 3)
        self.assertGreaterEqual(chunk.blocks.count(BLOCK_RUNE_STONE), 8)

        # Landmark geometry remains within the safe inner area of its chunk.
        for z in range(16):
            for x in range(16):
                border_magic = any(
                    chunk.get_block(x, y, z) in (BLOCK_ARCANE_CRYSTAL, BLOCK_OBSIDIAN, BLOCK_RUNE_STONE)
                    for y in range(1, 79)
                )
                if x in (0, 1, 14, 15) or z in (0, 1, 14, 15):
                    self.assertFalse(border_magic)

    def test_each_biome_selects_a_distinct_landmark_silhouette(self):
        generator = TerrainGenerator(42)
        selections = {
            biome: generator._landmark_builder(biome, 0.05, 123456).__name__
            for biome in (BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT)
        }
        self.assertEqual(selections[BIOME_PLAINS], '_make_waystone_circle')
        self.assertEqual(selections[BIOME_FOREST], '_make_verdant_sanctum')
        self.assertEqual(selections[BIOME_HILLS], '_make_wind_cairn')
        self.assertEqual(selections[BIOME_MOUNTAINS], '_make_storm_beacon')
        self.assertEqual(selections[BIOME_DESERT], '_make_sun_gate')

    def test_biome_landmarks_stay_inside_safe_chunk_area(self):
        generator = TerrainGenerator(42)
        builders = (
            generator._make_waystone_circle,
            generator._make_verdant_sanctum,
            generator._make_wind_cairn,
            generator._make_storm_beacon,
            generator._make_sun_gate,
        )
        for builder in builders:
            with self.subTest(builder=builder.__name__):
                chunk = Chunk(0, 0)
                builder(chunk, 32)
                self.assertGreater(chunk.blocks.count(BLOCK_RUNE_STONE), 5)
                self.assertGreater(chunk.blocks.count(BLOCK_LUMINOUS_BRICK), 0)
                self.assertGreater(chunk.blocks.count(BLOCK_ARCANE_CRYSTAL), 0)
                for z in range(16):
                    for x in range(16):
                        if x in (0, 1, 14, 15) or z in (0, 1, 14, 15):
                            border_magic = any(
                                chunk.get_block(x, y, z) in (
                                    BLOCK_ARCANE_CRYSTAL,
                                    BLOCK_LUMINOUS_BRICK,
                                    BLOCK_OBSIDIAN,
                                    BLOCK_RUNE_STONE,
                                )
                                for y in range(1, 64)
                            )
                            self.assertFalse(border_magic)

    def test_biome_micro_sites_are_compact_and_arcane(self):
        generator = TerrainGenerator(42)
        builders = (
            generator._make_firefly_waymark,
            generator._make_fungal_log,
            generator._make_whisper_cairn,
            generator._make_frost_crystals,
            generator._make_buried_sun_ribs,
        )
        magic = (BLOCK_ARCANE_CRYSTAL, BLOCK_LUMINOUS_BRICK, BLOCK_MOONSTONE, BLOCK_RUNE_STONE)
        for builder in builders:
            with self.subTest(builder=builder.__name__):
                chunk = Chunk(0, 0)
                for x in range(16):
                    for z in range(16):
                        chunk.set_block(x, 31, z, BLOCK_GRASS)
                builder(chunk, 8, 31, 8, 123456)
                self.assertGreater(sum(chunk.blocks.count(block) for block in magic), 0)
                for x in (0, 15):
                    for z in range(16):
                        self.assertFalse(any(chunk.get_block(x, y, z) in magic for y in range(32, 40)))
                for z in (0, 15):
                    for x in range(16):
                        self.assertFalse(any(chunk.get_block(x, y, z) in magic for y in range(32, 40)))

    def test_each_biome_has_a_distinct_navigable_architectural_accent(self):
        generator = TerrainGenerator(42)
        builders = {
            BIOME_PLAINS: generator._make_lantern_path,
            BIOME_FOREST: generator._make_living_arch,
            BIOME_HILLS: generator._make_wind_road,
            BIOME_MOUNTAINS: generator._make_frost_watch,
            BIOME_DESERT: generator._make_sun_colonnade,
        }
        selected_names = {
            generator._architectural_accent_builder(biome).__name__
            for biome in builders
        }
        self.assertEqual(len(selected_names), 5)

        magic = (BLOCK_ARCANE_CRYSTAL, BLOCK_LUMINOUS_BRICK, BLOCK_MOONSTONE, BLOCK_RUNE_STONE)
        for biome, builder in builders.items():
            with self.subTest(biome=biome):
                chunk = Chunk(0, 0)
                for x in range(16):
                    for z in range(16):
                        chunk.set_block(x, 35, z, BLOCK_GRASS)
                builder(chunk, 8, 35, 8, 123456)
                self.assertGreater(sum(chunk.blocks.count(block) for block in magic), 8)
                self.assertEqual(chunk.get_block(8, 36, 8), 0, "central corridor must stay walkable")
                self.assertEqual(chunk.get_block(8, 37, 8), 0, "central corridor needs head room")
                for z in range(16):
                    for x in range(16):
                        if x in (0, 1, 14, 15) or z in (0, 1, 14, 15):
                            self.assertFalse(any(chunk.get_block(x, y, z) in magic for y in range(36, 52)))

    def test_seed_42_vista_citadel_spans_chunks_and_is_order_independent(self):
        generator = TerrainGenerator(42)
        anchor = generator._vista_region_anchor(-1, 0)
        self.assertIsNotNone(anchor)
        self.assertEqual((anchor["x"], anchor["z"]), (-49, 57))
        self.assertEqual(anchor["biome"], BIOME_FOREST)

        min_cx = (anchor["x"] - 18) // CHUNK_WIDTH
        max_cx = (anchor["x"] + 18) // CHUNK_WIDTH
        min_cz = (anchor["z"] - 18) // CHUNK_WIDTH
        max_cz = (anchor["z"] + 18) // CHUNK_WIDTH
        coords = [(cx, cz) for cx in range(min_cx, max_cx + 1) for cz in range(min_cz, max_cz + 1)]

        def build(order):
            result = {}
            for cx, cz in order:
                chunk = Chunk(cx, cz)
                generator._make_vista_fragment(chunk, anchor)
                result[(cx, cz)] = bytes(chunk.blocks)
            return result

        forward = build(coords)
        backward = build(reversed(coords))
        self.assertEqual(forward, backward)

        magic = (BLOCK_ARCANE_CRYSTAL, BLOCK_LUMINOUS_BRICK, BLOCK_MOONSTONE, BLOCK_RUNE_STONE)
        occupied_chunks = 0
        world_positions = []
        for (cx, cz), payload in forward.items():
            chunk = Chunk(cx, cz)
            chunk.blocks[:] = payload
            if sum(chunk.blocks.count(block) for block in magic) > 0:
                occupied_chunks += 1
            for y in range(anchor["base_y"], anchor["base_y"] + 22):
                for z in range(16):
                    for x in range(16):
                        if chunk.get_block(x, y, z) in magic:
                            world_positions.append((cx * 16 + x, y, cz * 16 + z))
        self.assertGreaterEqual(occupied_chunks, 6)
        self.assertGreater(len(world_positions), 140)
        self.assertGreaterEqual(max(x for x, _, _ in world_positions) - min(x for x, _, _ in world_positions), 28)
        self.assertGreaterEqual(max(z for _, _, z in world_positions) - min(z for _, _, z in world_positions), 28)
        self.assertGreaterEqual(max(y for _, y, _ in world_positions) - min(y for _, y, _ in world_positions), 15)

        door_wx, door_wz = anchor["x"] + 4, anchor["z"]
        door_chunk = Chunk(door_wx // 16, door_wz // 16)
        door_chunk.blocks[:] = forward[(door_chunk.cx, door_chunk.cz)]
        door_x = door_wx - door_chunk.cx * 16
        door_z = door_wz - door_chunk.cz * 16
        for y in range(anchor["base_y"] + 1, anchor["base_y"] + 4):
            self.assertEqual(door_chunk.get_block(door_x, y, door_z), 0)
