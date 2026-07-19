import unittest

from server.build_library import (
    BIOME_NAMES,
    architectural_brief,
    classify_archetype,
    create_build_design,
)
from server.config import BOT_MAX_BLOCKS_PER_JOB, PLACEABLE_BLOCK_IDS
from server.terrain import (
    BIOME_DESERT,
    BIOME_FOREST,
    BIOME_HILLS,
    BIOME_MOUNTAINS,
    BIOME_PLAINS,
)


BIOMES = (BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT)
REQUESTS = {
    "fortress": "une forteresse avec des remparts",
    "grove": "un grand arbre sanctuaire",
    "tower": "une grande tour de guet",
    "sanctuary": "un sanctuaire ancien",
    "house": "une maison accueillante",
    "bridge": "un pont monumental",
    "fountain": "une fontaine magique",
}
MINIMUM_HEIGHTS = {
    "fortress": 12,
    "grove": 11,
    "tower": 12,
    "sanctuary": 7,
    "house": 9,
    "bridge": 5,
    "fountain": 7,
}


class BuildLibraryTests(unittest.TestCase):
    def test_accented_and_synonym_requests_select_expected_archetype(self):
        cases = {
            "une longère des druides": "house",
            "un château avec une muraille": "fortress",
            "un chêne gigantesque": "grove",
            "une chapelle oubliée": "sanctuary",
            "une passerelle suspendue": "bridge",
            "une oasis avec un bassin": "fountain",
            "un observatoire très haut": "tower",
        }
        for prompt, expected in cases.items():
            with self.subTest(prompt=prompt):
                self.assertEqual(classify_archetype(prompt), expected)

    def test_every_biome_and_archetype_produces_a_safe_layered_landmark(self):
        coordinate_signatures = set()
        material_signatures = set()
        titles = set()
        for biome in BIOMES:
            for expected, prompt in REQUESTS.items():
                with self.subTest(biome=biome, archetype=expected):
                    design = create_build_design(prompt, biome)
                    self.assertEqual(design.archetype, expected)
                    self.assertEqual(design.biome_name, BIOME_NAMES[biome])
                    self.assertGreater(len(design.blocks), 100)
                    self.assertLessEqual(len(design.blocks), BOT_MAX_BLOCKS_PER_JOB)

                    coordinates = [(x, y, z) for x, y, z, _ in design.blocks]
                    materials = {block for _, _, _, block in design.blocks}
                    self.assertEqual(len(coordinates), len(set(coordinates)))
                    self.assertTrue(all(y >= 0 for _, y, _ in coordinates))
                    self.assertEqual([y for _, y, _ in coordinates], sorted(y for _, y, _ in coordinates))
                    self.assertTrue(materials <= (PLACEABLE_BLOCK_IDS - {6}))
                    self.assertGreaterEqual(max(y for _, y, _ in coordinates), MINIMUM_HEIGHTS[expected])
                    self.assertGreaterEqual(len(materials), 4)
                    self.assertLessEqual(max(x for x, _, _ in coordinates) - min(x for x, _, _ in coordinates), 30)
                    self.assertLessEqual(max(z for _, _, z in coordinates) - min(z for _, _, z in coordinates), 30)
                    self.assertLessEqual(max(y for _, y, _ in coordinates), 24)

                    coordinate_signatures.add(tuple(coordinates))
                    material_signatures.add(tuple(sorted(materials)))
                    titles.add(design.title)

        # The library must contain real silhouettes, not one recolored fallback.
        self.assertGreaterEqual(len(coordinate_signatures), 20)
        self.assertGreaterEqual(len(material_signatures), 5)
        self.assertEqual(len(titles), len(BIOMES) * len(REQUESTS))

    def test_architectural_brief_contains_local_art_direction(self):
        brief = architectural_brief("un refuge", BIOME_MOUNTAINS)
        self.assertIn("Cimes de Verre", brief)
        self.assertIn("Loge du Cristallier", brief)
        self.assertIn("cristal arcanique", brief)
        self.assertIn("volumes creux praticables", brief)


if __name__ == "__main__":
    unittest.main()
