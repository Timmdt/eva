from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from voice.audio_player import AudioPlayer
from voice.config import VoiceConfig
from voice.text_chunker import SpeechChunker, sanitize_for_speech
from voice.voice_service import VoiceService
from voice.xtts_engine import XTTSEngine


class TextChunkerTest(unittest.TestCase):
    def test_emoji_sequences_are_removed_without_losing_german_text_or_numbers(self):
        self.assertEqual(sanitize_for_speech("Da bist du ja. 😊👨‍👩‍👧‍👦🇩🇪❤️"), "Da bist du ja.")
        self.assertEqual(
            sanitize_for_speech("Schritt 1️⃣: Prüfe 3,5 Volt bei 20 °C. ✅"),
            "Schritt 1: Prüfe 3,5 Volt bei 20 Grad Celsius.",
        )
        self.assertEqual(sanitize_for_speech("😊✨❤️ !!!"), "")
        self.assertEqual(
            sanitize_for_speech("Das Wort Enjoy bleibt normaler Text."),
            "Das Wort Enjoy bleibt normaler Text.",
        )

    def test_streaming_emoji_after_period_does_not_create_a_separate_speech_request(self):
        chunker = SpeechChunker(VoiceConfig(sentence_chunks_only=True))
        self.assertEqual(chunker.feed("Alles bereit.😊"), ["Alles bereit."])
        self.assertEqual(chunker.feed("👨‍"), [])
        self.assertEqual(chunker.feed("👩‍👧‍👦"), [])
        self.assertEqual(chunker.flush(), [])

    def test_short_sentences_share_context_and_final_short_reply_is_flushed(self):
        chunker = SpeechChunker(VoiceConfig(sentence_chunks_only=True, sentence_group_min_words=10))
        self.assertEqual(chunker.feed("Da bist du ja. "), [])
        self.assertEqual(
            chunker.feed("Was nehmen wir uns heute vor?"),
            ["Da bist du ja. Was nehmen wir uns heute vor?"],
        )
        self.assertEqual(chunker.flush(), [])
        self.assertEqual(chunker.feed("Alles bereit. 😊"), [])
        self.assertEqual(chunker.flush(), ["Alles bereit."])

    def config(self, **overrides):
        values = {
            "first_chunk_min_words": 5,
            "first_chunk_target_words": 8,
            "chunk_min_words": 10,
            "chunk_target_words": 18,
            "chunk_max_words": 30,
            "max_chunk_wait_ms": 350,
        }
        values.update(overrides)
        return VoiceConfig(**values)

    def test_first_complete_sentence_is_emitted_early(self):
        chunker = SpeechChunker(self.config())
        self.assertEqual(
            chunker.feed("Ja, das können wir jetzt gemeinsam machen. Danach folgt "),
            ["Ja, das können wir jetzt gemeinsam machen."],
        )

    def test_decimal_and_url_are_not_treated_as_sentence_end(self):
        chunker = SpeechChunker(self.config(first_chunk_min_words=2))
        self.assertEqual(chunker.feed("Qwen2.5 läuft unter https://example.test/api "), [])
        self.assertEqual(
            chunker.feed("weiter und antwortet danach normal."),
            ["Kwen zwei Punkt fünf läuft unter Link weiter und antwortet danach normal."],
        )

    def test_wait_limit_emits_a_safe_phrase(self):
        now = [0.0]
        chunker = SpeechChunker(self.config(sentence_chunks_only=False), clock=lambda: now[0])
        self.assertEqual(
            chunker.feed("Das ist eine ausreichend lange natürliche Einleitung ohne Ende"), []
        )
        now[0] = 0.4
        chunks = chunker.feed(" mit weiteren Worten")
        self.assertEqual(len(chunks), 1)
        self.assertNotEqual(chunks[0].split()[-1], "")

    def test_sentence_mode_does_not_split_at_comma_or_wait_limit(self):
        now = [0.0]
        chunker = SpeechChunker(self.config(sentence_chunks_only=True), clock=lambda: now[0])
        self.assertEqual(
            chunker.feed("Natürlich, der BMW E sechsundvierzig ist sehr bekannt,"),
            [],
        )
        now[0] = 1.0
        self.assertEqual(
            chunker.feed(" besonders für sein ausgewogenes Fahrverhalten."),
            [
                "Natürlich, der B M W E sechsundvierzig ist sehr bekannt, "
                "besonders für sein ausgewogenes Fahrverhalten."
            ],
        )

    def test_sentence_mode_emits_short_complete_sentence(self):
        chunker = SpeechChunker(self.config(sentence_chunks_only=True))
        self.assertEqual(chunker.feed("Mir geht es gut."), ["Mir geht es gut."])

    def test_complete_response_keeps_short_reply_in_one_chunk(self):
        chunker = SpeechChunker(self.config(response_chunk_max_words=55))
        chunks = chunker.complete_response(
            "Hi, mir geht es gut. Der BMW E46 wurde 1998 vorgestellt. "
            "Quelle: https://example.test/bmw"
        )
        self.assertEqual(len(chunks), 1)
        self.assertIn("B M W E sechsundvierzig", chunks[0])
        self.assertNotIn("Quelle", chunks[0])
        self.assertNotIn("http", chunks[0])

    def test_markdown_source_block_is_not_spoken(self):
        spoken = sanitize_for_speech(
            "Es war einmal ein stiller Wald.\n\n"
            "Quellen:\n\n"
            "- [Brüder Grimm](https://de.wikipedia.org/wiki/Br%C3%BCder_Grimm)\n"
            "- https://example.test/story"
        )
        self.assertEqual(spoken, "Es war einmal ein stiller Wald.")

    def test_complete_response_groups_long_text_at_sentence_boundaries(self):
        chunker = SpeechChunker(self.config(response_chunk_max_words=12))
        chunks = chunker.complete_response(
            "Der erste vollständige Satz enthält einige natürliche Wörter. "
            "Der zweite vollständige Satz bleibt mit dem ersten verbunden. "
            "Der dritte vollständige Satz beginnt den nächsten Abschnitt."
        )
        self.assertEqual(len(chunks), 3)
        self.assertTrue(all(chunk.endswith(".") for chunk in chunks))

    def test_markdown_code_urls_and_tables_are_not_read_raw(self):
        text = "**Hallo** [Doku](https://example.test)\n| A | B |\n```python\nprint(1)\n```"
        spoken = sanitize_for_speech(text)
        self.assertIn("Hallo Doku", spoken)
        self.assertNotIn("https", spoken)
        self.assertNotIn("print", spoken)
        self.assertNotIn("|", spoken)

    def test_german_abbreviations_dates_and_quotes_keep_their_sentence(self):
        chunker = SpeechChunker(self.config())
        text = "Dr. Weber prüft z. B. am 3. Oktober die Verbindung. „Alles bereit?“"
        self.assertEqual(
            chunker.feed(text),
            [
                "Doktor Weber prüft zum Beispiel am 3. Oktober die Verbindung.",
                "„Alles bereit?“",
            ],
        )

    def test_german_abbreviations_are_spoken_as_words(self):
        cases = {
            "Prüfe z.B. die Verbindung.": "Prüfe zum Beispiel die Verbindung.",
            "Prüfe z. B. die Verbindung.": "Prüfe zum Beispiel die Verbindung.",
            "Das gilt d.h. auch hier.": "Das gilt das heißt auch hier.",
            "Ggf. hilft ein Neustart bzw. ein Update.": "gegebenenfalls hilft ein Neustart beziehungsweise ein Update.",
            "Das dauert ca. 3,5 Sekunden.": "Das dauert circa 3,5 Sekunden.",
            "Kontrolliere Kabel usw. Danach starten.": "Kontrolliere Kabel und so weiter. Danach starten.",
            "Prüfe die Kabel usw.": "Prüfe die Kabel und so weiter.",
            "Prof. Weber prüft Nr. 3.": "Professor Weber prüft Nummer 3.",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(sanitize_for_speech(text), expected)

    def test_streamed_abbreviation_is_not_cut_into_letter_utterances(self):
        chunker = SpeechChunker(VoiceConfig(sentence_chunks_only=True))
        self.assertEqual(chunker.feed("Prüfe z."), [])
        self.assertEqual(
            chunker.feed(" B. die Verbindung."), ["Prüfe zum Beispiel die Verbindung."]
        )
        self.assertEqual(chunker.flush(), [])

    def test_layout_boundaries_and_excessive_punctuation_are_normalized(self):
        self.assertEqual(
            sanitize_for_speech("# Status\n\n* Verbindung prüfen\n2. Neustart versuchen"),
            "Status. Verbindung prüfen. Neustart versuchen.",
        )
        self.assertEqual(
            sanitize_for_speech("Moment… Das geht!!! Wirklich??"), "Moment. Das geht! Wirklich?"
        )
        self.assertEqual(
            sanitize_for_speech("Erster Absatz\n\nZweiter Absatz."),
            "Erster Absatz. Zweiter Absatz.",
        )

    def test_url_removal_keeps_sentence_punctuation(self):
        self.assertEqual(
            sanitize_for_speech("Siehe https://example.test/a. Danach weiter."),
            "Siehe Link. Danach weiter.",
        )

    def test_character_limit_prefers_clauses_without_losing_words(self):
        chunker = SpeechChunker(self.config(response_chunk_max_chars=80))
        text = (
            "Die Konfigurationsdatei wird vollständig geladen, "
            "bevor die Verbindung zum Datenbankserver überprüft wird, "
            "damit sämtliche Einstellungen zuverlässig verfügbar sind."
        )
        chunks = chunker.complete_response(text)
        self.assertEqual(" ".join(chunks), text)
        self.assertTrue(all(len(chunk) <= 80 for chunk in chunks))
        self.assertEqual(chunks[0], "Die Konfigurationsdatei wird vollständig geladen,")
        self.assertEqual(chunker.feed(text), chunks)

    def test_long_unpunctuated_text_is_split_only_between_words(self):
        chunker = SpeechChunker(self.config(response_chunk_max_chars=80))
        text = " ".join(["Konfigurationsprüfung"] * 20)
        chunks = chunker.complete_response(text)
        self.assertEqual(" ".join(chunks), text)
        self.assertTrue(all(len(chunk) <= 80 for chunk in chunks))
        self.assertTrue(all(chunker.pause_after(chunk) == 0 for chunk in chunks))

    def test_audition_lines_remain_verbatim_and_in_one_chunk(self):
        from tools.voice_samples import SAMPLES

        chunker = SpeechChunker(self.config())
        for _, text in SAMPLES:
            with self.subTest(text=text):
                self.assertEqual(chunker.complete_response(text), [text])

    def test_longest_pronunciation_rule_takes_precedence(self):
        self.assertEqual(
            sanitize_for_speech(
                "Qwen2.5",
                pronunciation_rules={"Qwen2": "wrong", "Qwen2.5": "Kwen zwei Punkt fünf"},
            ),
            "Kwen zwei Punkt fünf",
        )


class AudioQueueTest(unittest.TestCase):
    def test_audio_queue_writes_and_can_be_interrupted(self):
        received: list[bytes] = []
        heard = threading.Event()
        player = AudioPlayer(sink=lambda pcm, _rate: (received.append(pcm), heard.set()))
        player.begin(1)
        player.enqueue(1, b"\x01\x00" * 20, 24_000)
        self.assertTrue(heard.wait(1.0))
        player.stop(1)
        player.enqueue(1, b"\x02\x00" * 20, 24_000)
        time.sleep(0.05)
        player.shutdown()
        self.assertEqual(received, [b"\x01\x00" * 20])


class VoiceServiceTest(unittest.TestCase):
    def test_builtin_speaker_is_sent_without_reference_or_reference_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            python = Path(directory, "python")
            python.touch()
            service = VoiceService(
                VoiceConfig(
                    enabled=True,
                    python=python,
                    speaker="Damjan Chapman",
                    references=(Path(directory, "missing-reference.wav"),),
                ),
                audio_player=Mock(),
            )
            with (
                patch("voice.voice_service.subprocess.Popen") as spawn,
                patch("voice.voice_service.threading.Thread"),
            ):
                self.assertTrue(service.start(wait=False))
            command = spawn.call_args.args[0]
            self.assertEqual(command[command.index("--speaker") + 1], "Damjan Chapman")
            self.assertNotIn("--reference", command)
            self.assertEqual(service.status()["speaker_source"], "builtin")

    def test_speaker_selection_is_read_from_env_and_survives_path_resolution(self):
        with patch.dict(os.environ, {"EVA_TTS_SPEAKER": " Damjan Chapman "}, clear=True):
            config = VoiceConfig.from_env().resolved(Path("/tmp"))
        self.assertEqual(config.speaker, "Damjan Chapman")

    def test_overlong_identifier_stops_voice_and_next_response_can_recover(self):
        audio = Mock()
        service = VoiceService(VoiceConfig(enabled=True), audio_player=audio)
        service._ready = True
        service._send = Mock(return_value=True)
        with self.assertLogs("voice.voice_service", level="ERROR"):
            self.assertFalse(service.speak("x" * 500))
        self.assertIsNone(service._active_id)
        self.assertIn("zu langes Wort", service._error)
        audio.stop.assert_called()
        self.assertTrue(service.speak("Alles bereit."))
        self.assertEqual(service._error, "")

    def test_pauses_are_inserted_only_between_chunks_not_after_response(self):
        audio = Mock()
        service = VoiceService(VoiceConfig(enabled=True), audio_player=audio)
        service._active_id = 1
        pcm = base64.b64encode(b"\x01\x00" * 10).decode("ascii")
        events = [
            {"event": "audio", "first": True, "pcm": pcm},
            {"event": "chunk_end", "pause_after_ms": 100},
            {"event": "audio", "first": True, "pcm": pcm},
            {"event": "audio", "first": False, "pcm": pcm},
            {"event": "chunk_end", "pause_after_ms": 100},
            {"event": "response_end"},
        ]
        service._process = Mock(
            stdout=[
                json.dumps({"request_id": 1, "sample_rate": 24000, **event}) for event in events
            ]
        )
        service._read_events()
        queued = [call.args[1] for call in audio.enqueue.call_args_list]
        self.assertEqual(
            queued, [b"\x01\x00" * 10, b"\x00\x00" * 2400, b"\x01\x00" * 10, b"\x01\x00" * 10]
        )
        audio.finish.assert_called_once_with(1)
        self.assertEqual(service._pending_pause_ms, 0)

    def test_final_metrics_sum_current_chunks_and_ignore_canceled_request(self):
        service = VoiceService(VoiceConfig(enabled=True), audio_player=Mock())
        service._active_id = 2
        service.metrics.begin()
        events = [
            {
                "event": "chunk_end",
                "request_id": 1,
                "metrics": {"synthesis_seconds": 50, "audio_seconds": 100},
            },
            {"event": "response_end", "request_id": 1, "metrics": {"backend": "old"}},
            {
                "event": "chunk_end",
                "request_id": 2,
                "metrics": {"synthesis_seconds": 0.6, "audio_seconds": 2},
            },
            {
                "event": "chunk_end",
                "request_id": 2,
                "metrics": {"synthesis_seconds": 0.9, "audio_seconds": 3},
            },
            {"event": "response_end", "request_id": 2, "metrics": {"backend": "ggml"}},
            {
                "event": "chunk_end",
                "request_id": 1,
                "metrics": {"synthesis_seconds": 50, "audio_seconds": 100},
            },
        ]
        service._process = Mock(stdout=[json.dumps(event) for event in events])
        service._process.poll.return_value = None
        with service.subscribe_audio() as listener:
            service._read_events()
            published = list(listener.queue)
        endings = [event for event in published if event["type"] == "audio_end"]
        self.assertEqual(len(endings), 1)
        self.assertEqual(endings[0]["metrics"]["tts_synthesis_ms"], 1500)
        self.assertEqual(endings[0]["metrics"]["audio_seconds"], 5)
        self.assertEqual(service._worker_status["backend"], "ggml")
        self.assertEqual(service.metrics.snapshot()["tts_synthesis_ms"], 1500)
        service.metrics.begin()
        self.assertEqual(service.metrics.snapshot()["tts_synthesis_ms"], 0)

    def test_pause_duration_matches_the_text_boundary(self):
        service = VoiceService(VoiceConfig(enabled=True))
        self.assertEqual(service.chunker.pause_after("Alles bereit?“"), 100)
        self.assertEqual(service.chunker.pause_after("Wenn das funktioniert,"), 50)
        self.assertEqual(service.chunker.pause_after("mit allen"), 0)

    def test_stop_discards_pending_pause(self):
        audio = Mock()
        service = VoiceService(VoiceConfig(enabled=True), audio_player=audio)
        service._pending_pause_ms = 100
        service.stop()
        self.assertEqual(service._pending_pause_ms, 0)

    def test_disabled_service_does_not_spawn_worker(self):
        service = VoiceService(VoiceConfig(enabled=False))
        self.assertFalse(service.start())
        self.assertIsNone(service.start_response())

    def test_clean_chunks_are_queued_and_stop_is_sent(self):
        with tempfile.TemporaryDirectory() as directory:
            reference = Path(directory, "eva.wav")
            reference.write_bytes(b"RIFF")
            audio = Mock()
            service = VoiceService(
                VoiceConfig(
                    enabled=True,
                    engine="xtts_v2",
                    references=(reference,),
                    first_chunk_min_words=5,
                    first_chunk_target_words=8,
                ),
                project_root=Path(directory),
                audio_player=audio,
            )
            service._ready = True
            sent: list[tuple[str, dict]] = []
            service._send = lambda command, **values: sent.append((command, values)) or True
            request_id = service.start_response()
            service.feed_text("**Ja**, das können wir jetzt gemeinsam machen. ")
            self.assertFalse(any(command == "synthesize" for command, _ in sent))
            service.finish_response()
            speech = [values["text"] for command, values in sent if command == "synthesize"]
            self.assertEqual(speech, ["Ja, das können wir jetzt gemeinsam machen."])
            service._active_id = request_id
            service.stop()
            self.assertIn(("stop", {"request_id": request_id}), sent)
            audio.stop.assert_called()

    def test_low_vram_config_is_read(self):
        with patch.dict(os.environ, {"EVA_TTS_LOW_VRAM_MODE": "true"}, clear=False):
            self.assertTrue(VoiceConfig.from_env().low_vram_mode)


class SpeakerCacheTest(unittest.TestCase):
    def builtin_engine(self, speaker="Damjan Chapman"):
        return XTTSEngine(
            model_name="xtts",
            references=[Path("/missing-reference.wav")],
            speaker=speaker,
            language="de",
            device="cpu",
            cache_dir=Path("cache"),
            cache_speaker=True,
            low_vram_mode=True,
            stream_chunk_size=20,
        )

    def test_builtin_conditioning_uses_selected_speaker_without_cloning_or_cache(self):
        engine = self.builtin_engine()
        selected_latent, selected_embedding = Mock(), Mock()
        engine.model = Mock()
        engine.model.speaker_manager.speakers = {
            "Damjan Chapman": {
                "gpt_cond_latent": selected_latent,
                "speaker_embedding": selected_embedding,
            },
        }
        engine._load_conditioning_cache = Mock(side_effect=AssertionError("Reference cache used"))
        engine._save_conditioning_cache = Mock(
            side_effect=AssertionError("Reference cache written")
        )
        self.assertFalse(engine._load_conditioning("cpu"))
        self.assertIs(engine.gpt_cond_latent, selected_latent.to.return_value)
        self.assertIs(engine.speaker_embedding, selected_embedding.to.return_value)
        selected_latent.to.assert_called_once_with("cpu")
        engine.model.get_conditioning_latents.assert_not_called()

    def test_unknown_builtin_voice_fails_instead_of_reverting_to_female_reference(self):
        engine = self.builtin_engine("Not a real speaker")
        engine.model = Mock()
        engine.model.speaker_manager.speakers = {}
        with self.assertRaisesRegex(ValueError, "Unbekannte XTTS-Stimme"):
            engine._load_conditioning("cpu")
        engine.model.get_conditioning_latents.assert_not_called()

    def test_reference_conditioning_still_uses_existing_cache(self):
        engine = self.builtin_engine(speaker="")
        engine.torch = Mock()
        engine._load_conditioning_cache = Mock(return_value=True)
        engine.model = Mock()
        self.assertTrue(engine._load_conditioning("cpu"))
        engine._load_conditioning_cache.assert_called_once_with(engine.torch, "cpu")
        engine.model.get_conditioning_latents.assert_not_called()

    def test_cache_fingerprint_changes_with_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            reference = Path(directory, "eva.wav")
            reference.write_bytes(b"first")
            engine = XTTSEngine(
                model_name="xtts",
                references=[reference],
                language="de",
                device="cpu",
                cache_dir=Path(directory, "cache"),
                cache_speaker=True,
                low_vram_mode=True,
                stream_chunk_size=20,
            )
            first = engine._fingerprint()
            reference.write_bytes(b"second version")
            self.assertNotEqual(first, engine._fingerprint())

    def test_cuda_unavailable_has_clear_error(self):
        fake_torch = Mock()
        fake_torch.cuda.is_available.return_value = False
        engine = XTTSEngine(
            model_name="xtts",
            references=[],
            language="de",
            device="cuda",
            cache_dir=Path("cache"),
            cache_speaker=False,
            low_vram_mode=True,
            stream_chunk_size=20,
        )
        with self.assertRaisesRegex(RuntimeError, "CUDA ist nicht verfügbar"):
            engine._device(fake_torch)


if __name__ == "__main__":
    unittest.main()
