from __future__ import annotations

import json
import os
import queue
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from desktop_agent.companion_server import model_options, warm_chat_model
from interfaces.web_chat import WebChat
from voice.config import VoiceConfig
from voice.transport import voice_events
from voice.voice_service import VoiceService


class LiveVoice:
    ready = True
    active_request_id = None

    @contextmanager
    def subscribe_audio(self):
        self.messages = queue.Queue(maxsize=512)
        yield self.messages

    def start_response(self, *, buffer_response=None):
        self.buffer_response = buffer_response
        self.active_request_id = 1
        return 1

    def feed_text(self, text):
        self.messages.put({"type": "audio", "request_id": 1, "pcm": "AAA="})

    def finish_response(self):
        self.active_request_id = None
        self.messages.put({"type": "audio_end"})

    def stop(self):
        self.active_request_id = None


class VoiceTransportTest(unittest.TestCase):
    def test_failed_voice_request_start_returns_an_error_without_hanging(self):
        voice = LiveVoice()
        voice.start_response = Mock(side_effect=RuntimeError("Voice request failed"))
        events = list(voice_events(iter([]), voice, synthesize=True, timeout=1))
        self.assertEqual(events[0], {"type": "error", "error": "Voice request failed"})
        self.assertEqual(events[-1]["type"], "done")

    def test_chat_and_vision_have_independent_gpu_layer_limits(self):
        with patch.dict(
            os.environ,
            {
                "EVA_COMPANION_NUM_GPU": "0",
                "EVA_COMPANION_CHAT_NUM_GPU": "24",
                "EVA_COMPANION_VISION_NUM_GPU": "0",
                "EVA_COMPANION_NUM_CTX": "2048",
            },
            clear=True,
        ):
            self.assertEqual(model_options(), {"num_ctx": 2048, "num_gpu": 24})
            self.assertEqual(model_options(image=True), {"num_ctx": 2048, "num_gpu": 0})

    def test_gpu_placement_remains_compatible_with_the_legacy_setting(self):
        with patch.dict(os.environ, {"EVA_COMPANION_NUM_GPU": "12"}, clear=True):
            self.assertEqual(model_options()["num_gpu"], 12)
            self.assertEqual(model_options(image=True)["num_gpu"], 12)
        with patch.dict(os.environ, {}, clear=True):
            self.assertNotIn("num_gpu", model_options())

    def test_preload_keeps_cpu_model_resident_without_generating_chat_text(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"done":true}'
        opener = Mock()
        opener.open.return_value = response
        with (
            patch.dict(
                os.environ,
                {"EVA_COMPANION_NUM_GPU": "0", "EVA_COMPANION_KEEP_ALIVE": "-1m"},
                clear=True,
            ),
            patch(
                "desktop_agent.companion_server.urllib.request.build_opener", return_value=opener
            ),
        ):
            warm_chat_model("http://127.0.0.1:11434", "test-model")
        request = opener.open.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(payload["options"]["num_gpu"], 0)
        self.assertEqual(payload["keep_alive"], "-1m")
        self.assertEqual(payload["prompt"], "")
        self.assertNotIn("messages", payload)

    def test_audio_arrives_before_text_generation_finishes(self):
        release = threading.Event()

        def text():
            yield {"type": "delta", "text": "Alles bereit."}
            if not release.wait(2):
                raise RuntimeError("Transport buffered the entire text")
            yield {"type": "delta", "text": " Weiter geht es."}
            yield {"type": "done", "marker": "preserved"}

        stream = voice_events(text(), LiveVoice(), synthesize=True)
        try:
            self.assertEqual(next(stream)["type"], "audio")
            release.set()
            rest = list(stream)
        finally:
            release.set()
            stream.close()
        self.assertEqual(rest[-1], {"type": "done", "marker": "preserved"})
        self.assertEqual("".join(e.get("text", "") for e in rest), "Alles bereit. Weiter geht es.")
        self.assertEqual(sum(e["type"] == "audio_end" for e in rest), 1)

    def test_client_disconnect_cancels_speech_and_detaches_listener(self):
        voice = VoiceService(VoiceConfig(enabled=True), audio_player=Mock())
        voice._ready = True
        voice._send = Mock(return_value=True)

        def text():
            yield {"type": "delta", "text": "Alles bereit."}

        stream = voice_events(text(), voice, synthesize=True)
        self.assertEqual(next(stream)["type"], "delta")
        self.assertIsNotNone(voice.active_request_id)
        stream.close()
        self.assertIsNone(voice.active_request_id)
        self.assertEqual(voice._listeners, [])
        voice.audio.stop.assert_called()

    def test_slow_client_is_detached_without_blocking_other_clients(self):
        voice = VoiceService(VoiceConfig(enabled=True), audio_player=Mock())
        with voice.subscribe_audio() as slow, voice.subscribe_audio() as fast:
            for _ in range(slow.maxsize + 1):
                voice._publish({"type": "audio"})
                self.assertEqual(fast.get_nowait()["type"], "audio")
            self.assertEqual(slow.get_nowait()["type"], "audio_error")
            self.assertNotIn(slow, voice._listeners)
        self.assertEqual(voice._listeners, [])

    def test_text_still_works_without_tts(self):
        events = [{"type": "delta", "text": "Hallo."}, {"type": "done"}]
        self.assertEqual(list(voice_events(iter(events), None)), events)

    def test_webchat_forwards_live_audio_before_text_is_complete(self):
        release = threading.Event()

        class Eva:
            voice = LiveVoice()

            def receive_stream(self, message):
                self.voice.start_response()
                self.voice.feed_text("Alles bereit.")
                yield "Alles bereit."
                if not release.wait(2):
                    raise RuntimeError("Web chat buffered audio")
                self.voice.finish_response()

        web = WebChat(Eva(), Path("/tmp"))
        self.assertTrue(web.begin_chat())
        stream = web.events("Test")
        try:
            self.assertEqual(next(stream)["type"], "start")
            self.assertEqual(next(stream)["type"], "audio")
            release.set()
            rest = list(stream)
        finally:
            release.set()
            stream.close()
        self.assertEqual(rest[-1]["type"], "done")
        self.assertFalse(web.busy)
