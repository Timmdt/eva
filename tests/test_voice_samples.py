from __future__ import annotations

import json
import tempfile
import unittest
import wave
from pathlib import Path

from tools.voice_samples import SAMPLES, write_comparison


class VoiceComparisonTest(unittest.TestCase):
    def test_comparison_preserves_pcm_and_alternates_female_then_male(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            expected = []
            for index, (name, _) in enumerate(SAMPLES):
                for offset, variant in enumerate(("female", "male")):
                    folder = output / variant
                    folder.mkdir(exist_ok=True)
                    pcm = bytes([index * 2 + offset + 1, 0]) * 12
                    expected.append(pcm)
                    with wave.open(str(folder / (name + ".wav")), "wb") as target:
                        target.setnchannels(1)
                        target.setsampwidth(2)
                        target.setframerate(24000)
                        target.writeframes(pcm)
            result = write_comparison(output)
            with wave.open(str(result), "rb") as source:
                self.assertEqual(
                    source.readframes(source.getnframes()), (b"\x00\x00" * 18000).join(expected)
                )
            manifest = json.loads((output / "comparison.json").read_text())
            self.assertEqual(
                [entry["variant"] for entry in manifest["order"]], ["female", "male"] * 3
            )


if __name__ == "__main__":
    unittest.main()
