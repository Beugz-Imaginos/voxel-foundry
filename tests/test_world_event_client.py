import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class WorldEventClientTests(unittest.TestCase):
    def test_renderer_has_hard_caps_lod_and_distance_culling(self):
        source = (ROOT / "client" / "js" / "world_events.js").read_text(encoding="utf-8")
        self.assertIn("while (this.events.size >= 2)", source)
        self.assertIn("const motes = [10, 16, 24][this.detail]", source)
        self.assertIn("this.moteGeometry.setDrawRange", source)
        self.assertIn("distanceSq <= this.maxDistance * this.maxDistance", source)
        self.assertIn("reducedMotion", source)
        self.assertIn("event.materials.forEach((material) => material.dispose())", source)

    def test_network_events_drive_visuals_rewards_and_audio(self):
        main = (ROOT / "client" / "js" / "main.js").read_text(encoding="utf-8")
        audio = (ROOT / "client" / "js" / "audio.js").read_text(encoding="utf-8")
        html = (ROOT / "client" / "index.html").read_text(encoding="utf-8")
        for event_name in (
            "world_event_snapshot",
            "world_event_spawn",
            "world_event_end",
            "world_event_reward",
            "world_event_resolved",
        ):
            self.assertIn(f"network.on('{event_name}'", main)
        self.assertIn("worldEvents?.update(", main)
        self.assertIn("audio.worldWhisper", main)
        self.assertIn("worldWhisper(biome = 0, resolved = false", audio)
        self.assertIn('id="world-echo-counter"', html)

    def test_each_quality_profile_limits_event_detail(self):
        main = (ROOT / "client" / "js" / "main.js").read_text(encoding="utf-8")
        self.assertEqual(main.count("eventDetail:"), 4)
        self.assertIn("eventDetail: 0, eventDistance: 70", main)
        self.assertIn("eventDetail: 2, eventDistance: 132", main)
        self.assertIn("worldEvents?.setQuality(qualityProfile.eventDetail", main)


if __name__ == "__main__":
    unittest.main()
