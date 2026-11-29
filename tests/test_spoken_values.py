from __future__ import annotations

import unittest

from voice.config import VoiceConfig
from voice.text_chunker import SpeechChunker, sanitize_for_speech


class SpokenValuesTest(unittest.TestCase):
    def check_cases(self, cases):
        for original, expected in cases.items():
            with self.subTest(original=original):
                spoken = sanitize_for_speech(original)
                self.assertEqual(spoken, expected)
                self.assertEqual(sanitize_for_speech(spoken), spoken)

    def test_clock_times_use_hour_minute_and_optional_seconds(self):
        self.check_cases(
            {
                "Der Termin beginnt um 08:05 Uhr.": "Der Termin beginnt um acht Uhr fünf.",
                "01:01 Uhr": "ein Uhr eins",
                "00:00 Uhr": "null Uhr",
                "23:59Uhr": "dreiundzwanzig Uhr neunundfünfzig",
                "12:30 Uhr": "zwölf Uhr dreißig",
                "08:00 Uhr": "acht Uhr",
                "08:05:01 Uhr": "acht Uhr fünf und eine Sekunde",
                "08:00:09 Uhr": "acht Uhr und neun Sekunden",
            }
        )

    def test_prices_have_euros_and_decimal_cents_instead_of_digit_sequences(self):
        self.check_cases(
            {
                "Der Preis beträgt 1.234,56 Euro.": "Der Preis beträgt eintausendzweihundertvierunddreißig Euro und sechsundfünfzig Cent.",
                "11.234,56 EUR": "elftausendzweihundertvierunddreißig Euro und sechsundfünfzig Cent",
                "1,01 €": "ein Euro und ein Cent",
                "0,05 Euro": "fünf Cent",
                "0,01 Euro": "ein Cent",
                "0,50 €": "fünfzig Cent",
                "−0,05 EUR": "minus fünf Cent",
                "0,00 Euro": "null Euro",
                "2,5 Euro": "zwei Euro und fünfzig Cent",
                "25,00 Euro": "fünfundzwanzig Euro",
                "100 Euro": "einhundert Euro",
                "1.001 Euro": "eintausendein Euro",
                "−12,30 €": "minus zwölf Euro und dreißig Cent",
                "Der Betrag ist - 1,50 Euro": "Der Betrag ist minus ein Euro und fünfzig Cent",
                "+2,10 EUR": "plus zwei Euro und zehn Cent",
            }
        )

    def test_euro_symbol_prefix_and_typographic_grouping(self):
        self.check_cases(
            {
                "€ 1.234,56": "eintausendzweihundertvierunddreißig Euro und sechsundfünfzig Cent",
                "EUR 12,50": "zwölf Euro und fünfzig Cent",
                "1\u202f234,56 €": "eintausendzweihundertvierunddreißig Euro und sechsundfünfzig Cent",
                "1 234,56 Euro": "eintausendzweihundertvierunddreißig Euro und sechsundfünfzig Cent",
                "1.000.001,01 Euro": "eine Million ein Euro und ein Cent",
                "2.000.000.000 Euro": "zwei Milliarden Euro",
            }
        )

    def test_invalid_ambiguous_or_unrelated_values_are_not_reinterpreted(self):
        self.check_cases(
            {
                "1.1234,56 Euro": "1.1234,56 Euro",
                "EUR 1.1234,56": "EUR 1.1234,56",
                "1,234 Euro": "1,234 Euro",
                "12.50 Euro": "12.50 Euro",
                "108:05 Uhr": "108:05 Uhr",
                "25:05 Uhr": "25:05 Uhr",
                "08:65 Uhr": "08:65 Uhr",
                "Version 3.5, 0,03 Prozent und das Verhältnis 10:20.": "Version 3.5, 0,03 Prozent und das Verhältnis 10:20.",
                "08:05 ohne Einheit bleibt unverändert.": "08:05 ohne Einheit bleibt unverändert.",
                "1000000000000000 Euro": "1000000000000000 Euro",
            }
        )

    def test_urls_dates_and_paths_stay_literal_when_explicitly_read(self):
        text = "https://example.test/08:05Uhr?price=12,50Euro /tmp/08:05Uhr 2026-11-21"
        self.assertEqual(sanitize_for_speech(text, read_urls=True), text)

    def test_character_stream_and_grouped_chat_keep_whole_times_and_amounts(self):
        text = "Der Termin beginnt um 08:05 Uhr. Der Preis beträgt 1.234,56 Euro. Zum Schluss prüfen wir alles noch einmal."
        chunker = SpeechChunker(
            VoiceConfig(
                sentence_chunks_only=True,
                sentence_lookahead=True,
                sentence_group_min_words=20,
                sentence_group_min_sentences=2,
                sentence_group_max_sentences=3,
                response_chunk_max_chars=480,
            )
        )
        chunks = []
        for character in text:
            chunks.extend(chunker.feed(character))
        chunks.extend(chunker.flush())
        self.assertEqual(" ".join(chunks), sanitize_for_speech(text))
        self.assertIn("acht Uhr fünf", chunks[0])
        self.assertIn("Euro und sechsundfünfzig Cent", chunks[0])

    def test_bounded_chunks_keep_whole_values_and_sentence_ends(self):
        text = "Der Preis beträgt 1.234,56 Euro. Danach treffen wir uns um 08:05 Uhr."
        expected = "Der Preis beträgt eintausendzweihundertvierunddreißig Euro und sechsundfünfzig Cent. Danach treffen wir uns um acht Uhr fünf."
        chunks = SpeechChunker(VoiceConfig(response_chunk_max_chars=90)).complete_response(text)
        self.assertEqual(" ".join(chunks), expected)
        self.assertTrue(all(len(chunk) <= 90 for chunk in chunks))


if __name__ == "__main__":
    unittest.main()
