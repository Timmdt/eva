from __future__ import annotations

import unittest

from voice.config import VoiceConfig
from voice.text_chunker import SpeechChunker, sanitize_for_speech


class MathSpeechTest(unittest.TestCase):
    def test_arithmetic_is_spoken_explicitly_and_remains_stable_on_second_pass(self):
        cases = {
            "5+2=7": "5 plus 2 gleich 7",
            "8-3=5": "8 minus 3 gleich 5",
            "4 x 3 = 12": "4 mal 3 gleich 12",
            "2x3x4=24": "2 mal 3 mal 4 gleich 24",
            "12/4=3": "12 geteilt durch 4 gleich 3",
            "5%2=1": "5 modulo 2 gleich 1",
            "2*3=6": "2 mal 3 gleich 6",
            "12 ÷ 3 = 4": "12 geteilt durch 3 gleich 4",
            "2 × 3 = 6": "2 mal 3 gleich 6",
            "2*(3+4)=14": "2 mal (3 plus 4) gleich 14",
            "(8-2)/3=2": "(8 minus 2) geteilt durch 3 gleich 2",
            "-5+2=-3": "minus 5 plus 2 gleich minus 3",
            "1-2-3=-4": "1 minus 2 minus 3 gleich minus 4",
            "+5 − 2 = +3": "plus 5 minus 2 gleich plus 3",
            "3,5+1,5=5": "3,5 plus 1,5 gleich 5",
            "x = 3": "x gleich 3",
            "x + 2 = 5": "x plus 2 gleich 5",
            "a x b": "a mal b",
            "2 x a": "2 mal a",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                spoken = sanitize_for_speech(text)
                self.assertEqual(spoken, expected)
                self.assertEqual(sanitize_for_speech(spoken), expected)

    def test_percentages_and_explicit_operator_names(self):
        cases = {
            "25% und 3,5 % Rabatt.": "25 Prozent und 3,5 Prozent Rabatt.",
            "% + - x / und =": "Prozent plus minus mal geteilt durch und gleich",
            "Die Rechenzeichen sind %, +, -, x, / und =.": "Die Rechenzeichen sind Prozent, plus, minus, mal, geteilt durch und gleich.",
            "%": "Prozent",
            "+": "plus",
            "-": "minus",
            "x": "mal",
            "/": "geteilt durch",
            "=": "gleich",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(sanitize_for_speech(text), expected)

    def test_math_pictographs_survive_but_decorative_emoji_do_not(self):
        self.assertEqual(sanitize_for_speech("2 ➕ 3 🟰 5 ✅"), "2 plus 3 gleich 5")
        chunker = SpeechChunker(VoiceConfig(sentence_chunks_only=True))
        parts = chunker.feed("6 ➗") + chunker.feed(" 2 🟰 3. 😊") + chunker.flush()
        self.assertEqual(parts, ["6 geteilt durch 2 gleich 3."])

    def test_temperature_units_are_explicit_and_preserve_signs_and_decimal_values(self):
        for text, expected in {
            "20°C": "20 Grad Celsius",
            "20 ° C.": "20 Grad Celsius.",
            "−5 °C und +3,5°C.": "minus 5 Grad Celsius und plus 3,5 Grad Celsius.",
            "°C": "Grad Celsius",
            "Die Einheit heißt °Celsius.": "Die Einheit heißt Grad Celsius.",
            "20℃ und 68℉.": "20 Grad Celsius und 68 Grad Fahrenheit.",
            "C++ und CPU bleiben gleich.": "C++ und CPU bleiben gleich.",
        }.items():
            with self.subTest(text=text):
                spoken = sanitize_for_speech(text)
                self.assertEqual(spoken, expected)
                self.assertEqual(sanitize_for_speech(spoken), spoken)
        chunker = SpeechChunker(VoiceConfig(sentence_chunks_only=True))
        self.assertEqual(chunker.feed("Es sind 20 °"), [])
        self.assertEqual(chunker.feed("C."), ["Es sind 20 Grad Celsius."])

    def test_dates_paths_identifiers_and_variables_do_not_become_arithmetic(self):
        text = (
            "Am 21/11/2026 und 2026-11-21. Prüfe /api/v1, ./config/a-b.json "
            "und C:\\Temp\\config.ini. RTX-2070, x86, C++, I/O und E-Mail. "
            "Die Variable x bleibt x."
        )
        self.assertEqual(sanitize_for_speech(text), text)
        url = "https://example.test/a/b?q=2+3&n=50%25"
        self.assertEqual(sanitize_for_speech(url, read_urls=True), url)

    def test_markdown_and_long_response_splitting_preserve_arithmetic(self):
        self.assertEqual(
            sanitize_for_speech("**Ergebnis:** 2*3=6\n\n- Verbindung prüfen\n+ Neustart testen"),
            "Ergebnis: 2 mal 3 gleich 6. Verbindung prüfen. Neustart testen.",
        )
        chunker = SpeechChunker(VoiceConfig(response_chunk_max_words=8))
        chunks = chunker.complete_response(
            "Die erste Rechnung ist 5+2=7. Danach berechnen wir 12/4=3."
        )
        spoken = " ".join(chunks)
        self.assertEqual(
            spoken,
            "Die erste Rechnung ist 5 plus 2 gleich 7. Danach berechnen wir 12 geteilt durch 4 gleich 3.",
        )


if __name__ == "__main__":
    unittest.main()
