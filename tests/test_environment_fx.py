from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class EnvironmentFxTests(unittest.TestCase):
    def test_every_biome_has_a_distinct_environment_profile(self):
        source = (ROOT / "client/js/environment_fx.js").read_text(encoding="utf-8")
        for biome in (
            "BIOME_PLAINS",
            "BIOME_FOREST",
            "BIOME_HILLS",
            "BIOME_MOUNTAINS",
            "BIOME_DESERT",
        ):
            self.assertIn(f"[{biome}]", source)
        self.assertIn("disturb(position, velocity", source)
        self.assertIn("pulse(origin, radius", source)
        self.assertIn("context.reducedMotion", source)
        self.assertIn("context.underwater", source)

    def test_vegetation_reacts_to_player_weather_and_relic_pulses(self):
        mesh_source = (ROOT / "client/js/chunk_mesh.js").read_text(encoding="utf-8")
        main_source = (ROOT / "client/js/main.js").read_text(encoding="utf-8")
        weather_source = (ROOT / "client/js/weather.js").read_text(encoding="utf-8")
        for uniform in (
            "uPlayerPosition",
            "uPlayerSpeed",
            "uWeatherWind",
            "uPulseOrigin",
            "uPulseRadius",
            "uPulseStrength",
        ):
            self.assertIn(uniform, mesh_source)
        self.assertIn("updateVegetationDynamics(", main_source)
        self.assertIn("triggerVegetationPulse(", main_source)
        self.assertIn("environmentFx?.disturb", main_source)
        self.assertIn("environmentFx?.pulse", main_source)
        self.assertIn("getEnvironmentState()", weather_source)

    def test_nearby_architecture_uses_a_bounded_warm_light_pool(self):
        discovery_source = (ROOT / "client/js/discovery.js").read_text(encoding="utf-8")
        main_source = (ROOT / "client/js/main.js").read_text(encoding="utf-8")
        self.assertIn("this.lanternLights = [", discovery_source)
        self.assertIn("warmClusters.length >= this.lanternLights.length + 1", discovery_source)
        self.assertIn("discovery.update(now / 1000, skyManager.nightFactor)", main_source)
        mesh_source = (ROOT / "client/js/chunk_mesh.js").read_text(encoding="utf-8")
        self.assertIn("const runeGlowSample", mesh_source)
        self.assertIn("exposed && runeGlowSample", mesh_source)


if __name__ == "__main__":
    unittest.main()
