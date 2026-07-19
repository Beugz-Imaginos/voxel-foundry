import pathlib
import unittest

from server.config import VIEW_RADIUS
from server.network import _clamp_view_radius
from server.player import Player


ROOT = pathlib.Path(__file__).resolve().parents[1]


class PerformanceProfileTests(unittest.TestCase):
    def test_view_radius_is_bounded_per_player(self):
        self.assertEqual(_clamp_view_radius(-20), 3)
        self.assertEqual(_clamp_view_radius(4), 4)
        self.assertEqual(_clamp_view_radius(6), 6)
        self.assertEqual(_clamp_view_radius(999), VIEW_RADIUS)
        self.assertEqual(_clamp_view_radius("invalid", 5), 5)

        player = Player("test", "Test", None)
        self.assertEqual(player.view_radius, VIEW_RADIUS)

    def test_client_profiles_scale_expensive_rendering(self):
        main = (ROOT / "client" / "js" / "main.js").read_text(encoding="utf-8")
        for profile in ("eco", "balanced", "adaptive", "epic"):
            self.assertIn(f"{profile}:", main)
        self.assertIn("updateAdaptiveQuality(rawFrameMs, now)", main)
        self.assertIn("processChunkMeshQueue(qualityProfile.meshBudgetMs)", main)
        self.assertIn("network.sendViewRadius(qualityProfile.viewRadius)", main)
        self.assertIn("MAX_CHUNK_MESH_CACHE = 192", main)
        self.assertIn("updateChunkLod(camera.position)", main)
        self.assertIn("vegetationDistance", main)

        chunk_mesh = (ROOT / "client" / "js" / "chunk_mesh.js").read_text(encoding="utf-8")
        for layer in ("solid", "water", "vegetation", "props", "glowProps", "magic", "magicHalo"):
            self.assertIn(f"chunkLayer = '{layer}'", chunk_mesh)

    def test_distant_creatures_use_single_mesh_lod(self):
        creatures = (ROOT / "client" / "js" / "creatures.js").read_text(encoding="utf-8")
        main = (ROOT / "client" / "js" / "main.js").read_text(encoding="utf-8")
        self.assertIn("_buildFarLod(type, safeBiome)", creatures)
        self.assertIn("new THREE.MeshLambertMaterial", creatures)
        self.assertIn("creature.detailMeshes.forEach", creatures)
        self.assertIn("group.position.distanceToSquared(cameraPosition)", creatures)
        self.assertIn("creatureManager.animate(dt, skyManager.nightFactor, camera.position)", main)

    def test_network_serializes_chunk_decoding(self):
        network = (ROOT / "client" / "js" / "network.js").read_text(encoding="utf-8")
        self.assertIn("this.messageChain = Promise.resolve()", network)
        self.assertIn("this.messageChain = this.messageChain.then", network)
        self.assertIn("view_radius: viewRadius", network)

    def test_raw_chunk_cache_keeps_epic_ring_with_bounded_headroom(self):
        world = (ROOT / "client" / "js" / "world.js").read_text(encoding="utf-8")
        self.assertIn("const MAX_CHUNK_CACHE = 384", world)
        self.assertGreaterEqual(384, (VIEW_RADIUS * 2 + 1) ** 2)


if __name__ == "__main__":
    unittest.main()
