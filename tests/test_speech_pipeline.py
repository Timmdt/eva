from __future__ import annotations

import threading
import unittest
from unittest.mock import Mock, patch

from voice.config import VoiceConfig
from voice.synthesis_queue import SynthesisQueue
from voice.text_chunker import SpeechChunker
from voice.voice_service import VoiceService
from voice.xtts_worker import _synthesize_tasks


def speech(text, request_id=1, pause=0):
    return {"kind": "synthesize", "request_id": request_id, "text": text, "pause_after_ms": pause}


class SynthesisQueueTest(unittest.TestCase):
    def test_disabled_batching_preserves_each_speech_task(self):
        tasks = SynthesisQueue(adaptive=False)
        for text in ("Erster Satz.", "Zweiter Satz.", "Dritter Satz."):
            tasks.put(speech(text))
        actual = []
        for _ in range(3):
            task, cancel = tasks.get()
            actual.append(task["text"])
            tasks.complete(1, cancel)
        self.assertEqual(actual, ["Erster Satz.", "Zweiter Satz.", "Dritter Satz."])
        tasks.close()

    def test_first_sentence_starts_alone_and_backlog_is_bounded_and_coalesced(self):
        tasks = SynthesisQueue(adaptive=True, max_chars=100, max_words=8)
        for text in (
            "Erster Satz.",
            "Zweiter Satz.",
            "Dritter Satz.",
            "Vierter Satz.",
            "Ein letzter vollständiger Satz.",
        ):
            tasks.put(speech(text, pause=30))
        tasks.put({"kind": "finish", "request_id": 1})
        first, cancel = tasks.get()
        self.assertEqual(first["text"], "Erster Satz.")
        self.assertEqual(first["batched_chunks"], 1)
        tasks.complete(1, cancel)
        following, cancel = tasks.get()
        self.assertEqual(following["text"], "Zweiter Satz. Dritter Satz. Vierter Satz.")
        self.assertEqual(following["batched_chunks"], 3)
        self.assertEqual(following["pause_after_ms"], 30)
        tasks.complete(1, cancel)
        last, cancel = tasks.get()
        self.assertEqual(last["text"], "Ein letzter vollständiger Satz.")
        tasks.complete(1, cancel)
        self.assertEqual(tasks.get()[0]["kind"], "finish")
        tasks.close()
        self.assertIsNone(tasks.get())

    def test_character_limit_and_request_boundaries_are_respected(self):
        tasks = SynthesisQueue(adaptive=True, max_chars=24, max_words=100)
        tasks.put(speech("Start."))
        task, cancel = tasks.get()
        tasks.complete(1, cancel)
        tasks.put(speech("Dieser Satz bleibt."))
        tasks.put(speech("Auch dieser Satz bleibt."))
        tasks.put({"kind": "finish", "request_id": 1})
        tasks.put(speech("Ein neuer Auftrag.", request_id=2))
        for expected in ("Dieser Satz bleibt.", "Auch dieser Satz bleibt."):
            task, cancel = tasks.get()
            self.assertEqual(task["text"], expected)
            tasks.complete(1, cancel)
        self.assertEqual(tasks.get()[0]["kind"], "finish")
        self.assertEqual(tasks.get()[0]["request_id"], 2)
        tasks.close()

    def test_cancel_is_atomic_with_dequeue_and_rejects_late_old_commands(self):
        tasks = SynthesisQueue(adaptive=True)
        tasks.put(speech("Alter erster Satz."))
        _, cancel = tasks.get()
        tasks.put(speech("Alter wartender Satz."))
        tasks.cancel(1)
        self.assertTrue(cancel.is_set())
        tasks.put(speech("Verspäteter alter Satz."))
        tasks.put({"kind": "finish", "request_id": 1})
        tasks.put(speech("Neuer Satz.", request_id=2))
        tasks.complete(1, cancel)
        task, new_cancel = tasks.get()
        self.assertEqual(task["text"], "Neuer Satz.")
        self.assertFalse(new_cancel.is_set())
        tasks.close()
        self.assertTrue(new_cancel.is_set())

    def test_worker_sends_first_audio_then_synthesizes_pending_sentences_together(self):
        tasks = SynthesisQueue(adaptive=True)
        first_audio, release, done = threading.Event(), threading.Event(), threading.Event()
        events, texts = [], []

        class Engine:
            sample_rate = 24000
            last_metrics = {}

            def status(self):
                return {}

            def stream_pcm(self, text, cancel):
                texts.append(text)
                yield b"\0\0" * 10
                if len(texts) == 1 and not release.wait(2):
                    raise RuntimeError("First audio did not reach the client")

        class Protocol:
            def emit(self, event, **values):
                events.append({"event": event, **values})
                if event == "audio":
                    first_audio.set()
                if event == "response_end":
                    done.set()

        thread = threading.Thread(target=_synthesize_tasks, args=(Engine(), Protocol(), tasks))
        thread.start()
        try:
            tasks.put(speech("Erster Satz."))
            self.assertTrue(first_audio.wait(2))
            tasks.put(speech("Zweiter Satz."))
            tasks.put(speech("Dritter Satz."))
            tasks.put({"kind": "finish", "request_id": 1})
            release.set()
            self.assertTrue(done.wait(2))
        finally:
            release.set()
            tasks.close()
            thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(texts, ["Erster Satz.", "Zweiter Satz. Dritter Satz."])
        self.assertEqual(
            [e["batched_chunks"] for e in events if e["event"] == "chunk_start"], [1, 2]
        )
        self.assertEqual([e["event"] for e in events][-1], "response_end")


class StreamingSentenceTest(unittest.TestCase):
    def chunker(self):
        return SpeechChunker(VoiceConfig(sentence_chunks_only=True, sentence_lookahead=True))

    def test_first_complete_sentence_is_released_before_the_second_is_written(self):
        chunker = self.chunker()
        self.assertEqual(chunker.feed("Die Verbindung steht."), [])
        self.assertEqual(chunker.feed(" Jetzt"), ["Die Verbindung steht."])
        self.assertEqual(chunker.feed(" prüfen wir die Konfiguration."), [])
        self.assertEqual(chunker.flush(), ["Jetzt prüfen wir die Konfiguration."])

    def test_decimal_and_abbreviation_token_edges_do_not_start_an_early_utterance(self):
        chunker = self.chunker()
        result = []
        for fragment in (
            "Wir prüfen z.",
            " B.",
            " die Version 3.",
            "5 bei 20 °",
            "C.",
            " Danach weiter.",
        ):
            result.extend(chunker.feed(fragment))
        result.extend(chunker.flush())
        self.assertEqual(
            result,
            ["Wir prüfen zum Beispiel die Version 3.5 bei 20 Grad Celsius.", "Danach weiter."],
        )

    def test_code_and_source_footer_never_leak_into_following_utterances(self):
        chunker = self.chunker()
        chunks = []
        for fragment in (
            "Die Verbindung steht. ",
            "```python\nsecret.run(). ",
            "other.call().\n```\nWeiter geht es. ",
            "Quellen:",
            "\nEin Referenztitel. ",
            "Noch ein Titel. ",
        ):
            chunks.extend(chunker.feed(fragment))
        chunks.extend(chunker.flush())
        self.assertEqual(
            chunks, ["Die Verbindung steht.", "Codebeispiel ausgelassen. Weiter geht es."]
        )
        chunker = self.chunker()
        self.assertEqual(
            chunker.feed("Die Antwort steht. Quellen: Ein Titel."), ["Die Antwort steht."]
        )
        self.assertEqual(chunker.feed(" Zweiter Titel."), [])
        self.assertEqual(chunker.flush(), [])

    def test_an_ordered_list_number_is_not_spoken_as_a_separate_sentence(self):
        chunker = self.chunker()
        self.assertEqual(chunker.feed("1. "), [])
        self.assertEqual(chunker.feed("Prüfe die Verbindung. "), ["Prüfe die Verbindung."])

    def test_complete_text_override_is_limited_to_one_response(self):
        service = VoiceService(
            VoiceConfig(enabled=True, response_buffering=False), audio_player=Mock()
        )
        service._ready = True
        service._send = Mock(return_value=True)
        service.start_response(buffer_response=True)
        self.assertEqual(service.feed_text("Erster Satz. Zweiter Satz."), [])
        self.assertEqual(service.finish_response(), ["Erster Satz. Zweiter Satz."])
        service.start_response()
        self.assertEqual(
            service.feed_text("Jetzt geht es sofort los."), ["Jetzt geht es sofort los."]
        )


class GroupedSentenceTest(unittest.TestCase):
    def config(self, **overrides):
        values = {
            "enabled": True,
            "response_buffering": False,
            "sentence_chunks_only": True,
            "sentence_lookahead": True,
            "sentence_group_min_words": 20,
            "sentence_group_min_sentences": 2,
            "sentence_group_max_sentences": 3,
            "response_chunk_max_chars": 480,
            "response_chunk_max_words": 90,
        }
        return VoiceConfig(**{**values, **overrides})

    def test_one_long_sentence_waits_for_second_confirmed_sentence(self):
        chunker = SpeechChunker(self.config())
        first = "Ich habe die Verbindung und alle Einstellungen sorgfältig geprüft und den Fehler in der Konfiguration gefunden."
        second = "Wir korrigieren das jetzt gemeinsam."
        self.assertEqual(chunker.feed(first + " "), [])
        self.assertEqual(chunker.feed(second), [])
        self.assertEqual(chunker.feed(" Danach"), [first + " " + second])
        self.assertEqual(chunker.flush(), ["Danach"])

    def test_three_short_sentences_release_without_waiting_for_twenty_words(self):
        chunker = SpeechChunker(self.config())
        self.assertEqual(chunker.feed("Alles bereit. Ich bin da. "), [])
        self.assertEqual(chunker.feed("Wir können anfangen."), [])
        self.assertEqual(
            chunker.feed(" Danach"), ["Alles bereit. Ich bin da. Wir können anfangen."]
        )

    def test_final_short_reply_is_flushed_as_one_group(self):
        chunker = SpeechChunker(self.config())
        self.assertEqual(chunker.feed("Da bist du ja. Was nehmen wir uns heute vor?"), [])
        self.assertEqual(chunker.flush(), ["Da bist du ja. Was nehmen wir uns heute vor?"])
        self.assertEqual(chunker.flush(), [])

    def test_large_token_batch_preserves_group_boundaries_and_all_final_words(self):
        chunker = SpeechChunker(self.config())
        text = (
            "Alles bereit. Ich bin da. Wir fangen an. Das klappt. Jetzt weiter. Bis gleich. Fertig."
        )
        chunks = chunker.feed(text)
        chunks.extend(chunker.flush())
        self.assertEqual(
            chunks,
            [
                "Alles bereit. Ich bin da. Wir fangen an.",
                "Das klappt. Jetzt weiter. Bis gleich.",
                "Fertig.",
            ],
        )
        self.assertEqual(" ".join(chunks), text)

    def test_character_stream_keeps_abbreviations_units_and_code_together(self):
        chunker = SpeechChunker(self.config())
        text = "Wir prüfen z. B. die Version 3.5 bei 20 °C. Danach lesen wir die Konfiguration sorgfältig und kontrollieren alle gespeicherten Werte. ```python\nsecret.run().\n```\nWeiter geht es. Quellen:\nEin Referenztitel."
        chunks = []
        for character in text:
            chunks.extend(chunker.feed(character))
        chunks.extend(chunker.flush())
        self.assertEqual(
            chunks,
            [
                "Wir prüfen zum Beispiel die Version 3.5 bei 20 Grad Celsius. Danach lesen wir die Konfiguration sorgfältig und kontrollieren alle gespeicherten Werte.",
                "Codebeispiel ausgelassen. Weiter geht es.",
            ],
        )

    def test_service_sends_first_group_before_finish_and_keeps_final_tail(self):
        service = VoiceService(self.config(), audio_player=Mock())
        service._ready = True
        service._send = Mock(return_value=True)
        service.start_response()
        self.assertEqual(service.feed_text("Alles bereit. Ich bin da. "), [])
        self.assertFalse(service._send.call_args_list)
        self.assertEqual(
            service.feed_text("Wir können anfangen. Danach"),
            ["Alles bereit. Ich bin da. Wir können anfangen."],
        )
        self.assertEqual(service.finish_response(), ["Danach"])
        self.assertEqual(
            [call.args[0] for call in service._send.call_args_list],
            ["synthesize", "synthesize", "finish"],
        )

    def test_group_sentence_settings_are_read_from_environment(self):
        with patch.dict(
            "os.environ",
            {
                "EVA_TTS_SENTENCE_GROUP_MIN_SENTENCES": "2",
                "EVA_TTS_SENTENCE_GROUP_MAX_SENTENCES": "3",
            },
        ):
            config = VoiceConfig.from_env()
        self.assertEqual(config.sentence_group_min_sentences, 2)
        self.assertEqual(config.sentence_group_max_sentences, 3)


if __name__ == "__main__":
    unittest.main()
