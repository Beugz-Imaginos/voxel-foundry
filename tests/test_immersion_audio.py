import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ImmersionAudioTests(unittest.TestCase):
    def test_ambience_reuses_persistent_audio_sources(self):
        audio = (ROOT / "client" / "js" / "audio.js").read_text(encoding="utf-8")
        self.assertIn("_initAmbience()", audio)
        self.assertIn("source.loop = true", audio)
        self.assertIn("this.noiseBuffers", audio)
        self.assertIn("updateAmbience({", audio)
        self.assertIn("weather === 'rain'", audio)
        self.assertIn("underwater ? 420 : 12000", audio)
        self.assertIn("_worldCall(profile.call, nightFactor)", audio)
        self.assertIn("secretAwakening(biome = 0)", audio)

    def test_creature_calls_are_spatial_state_driven_and_voice_limited(self):
        main = (ROOT / "client" / "js" / "main.js").read_text(encoding="utf-8")
        audio = (ROOT / "client" / "js" / "audio.js").read_text(encoding="utf-8")
        self.assertIn("creatureVoice({ id, type, state", audio)
        self.assertIn("this.activeCreatureVoices >= this.creatureVoiceBudget", audio)
        self.assertIn("ctx.createStereoPanner", audio)
        self.assertIn("this.creatureVoiceCooldowns", audio)
        self.assertIn("state === 'howling'", audio)
        self.assertIn("state === 'blessing'", audio)
        self.assertIn("audio.setCreatureVoiceBudget(qualityProfile.creatureVoices)", main)
        self.assertIn("audio.creatureVoice({", main)
        self.assertIn("c.state !== previousState", main)

    def test_footsteps_follow_the_block_under_the_player(self):
        main = (ROOT / "client" / "js" / "main.js").read_text(encoding="utf-8")
        audio = (ROOT / "client" / "js" / "audio.js").read_text(encoding="utf-8")
        self.assertIn("const getFootstepSurface", main)
        self.assertIn("audio.footstep(getFootstepSurface(), controller.isSprinting)", main)
        self.assertIn("audio.secretAwakening(msg.biome)", main)
        for surface in ("stone", "wood", "sand", "crystal", "earth"):
            self.assertIn(f"'{surface}'", audio)


if __name__ == "__main__":
    unittest.main()
