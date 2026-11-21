from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from desktop_agent.companion_server import handler_factory
from tests.test_companion import TOKEN, serving
from tests.test_voice_transport import LiveVoice

WEB_TOKEN = "web-" + "b" * 48


class TestVoice(LiveVoice):
    def feed_text(self, text):
        self.last_text = text
        self.messages.put(
            {
                "type": "audio",
                "request_id": 1,
                "pcm": base64.b64encode(b"\x01\x00" * 2400).decode(),
                "sample_rate": 24000,
                "volume": 0.9,
            }
        )


class VoicePlaygroundTest(unittest.TestCase):
    def test_quantization_page_and_samples_use_separate_fixed_model_ids(self):
        handler = handler_factory(
            TOKEN, "http://127.0.0.1:11434", voice=TestVoice(), web_token=WEB_TOKEN
        )
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("interfaces.voice_playground.QUANTIZED_SAMPLES", Path(folder)),
        ):
            root = Path(folder)
            (root / "catalogue.json").write_text(json.dumps({"samples": [], "models": []}))
            for model in ("original", "bf16", "q8", "q4"):
                (root / model).mkdir()
                (root / model / "01-begruessung.wav").write_bytes(b"RIFF-" + model.encode())
            with serving(handler) as base:
                with urllib.request.urlopen(base + "/quantisierung") as response:
                    self.assertIn(b"comparison.js", response.read())
                for endpoint in (
                    "/api/qwen-quantization",
                    "/api/qwen-quantization/q8/01-begruessung",
                ):
                    with self.assertRaises(urllib.error.HTTPError) as denied:
                        self.request(base, endpoint, token=TOKEN)
                    self.assertEqual(denied.exception.code, 401)
                for model in ("original", "bf16", "q8", "q4"):
                    with self.request(
                        base, f"/api/qwen-quantization/{model}/01-begruessung"
                    ) as response:
                        self.assertEqual(response.read(), b"RIFF-" + model.encode())
                for path in ("f5/01-begruessung", "q8/private", "q8/../../.env", "q8/04-pip"):
                    with self.assertRaises(urllib.error.HTTPError) as missing:
                        self.request(base, "/api/qwen-quantization/" + path)
                    self.assertEqual(missing.exception.code, 404)

    def test_comparison_page_and_assets_are_public_but_recordings_need_web_token(self):
        handler = handler_factory(
            TOKEN, "http://127.0.0.1:11434", voice=TestVoice(), web_token=WEB_TOKEN
        )
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("interfaces.voice_playground.COMPARISON_SAMPLES", Path(folder)),
        ):
            root = Path(folder)
            catalogue = {"models": [{"id": "f5"}, {"id": "qwen"}, {"id": "cosy"}], "samples": []}
            (root / "catalogue.json").write_text(json.dumps(catalogue))
            for model in ("f5", "qwen", "cosy"):
                (root / model).mkdir()
                (root / model / "01-begruessung.wav").write_bytes(b"RIFF-" + model.encode())
                (root / model / "private.wav").write_bytes(b"private")
            with serving(handler) as base:
                for path in ("/vergleich", "/vergleich/", "/comparison.js", "/comparison.css"):
                    with urllib.request.urlopen(base + path) as response:
                        raw = response.read()
                        self.assertTrue(raw)
                        self.assertNotIn(WEB_TOKEN.encode(), raw)
                        self.assertIn(
                            "frame-ancestors 'none'", response.headers["Content-Security-Policy"]
                        )
                for path in ("/api/voice-comparison", "/api/voice-comparison/qwen/01-begruessung"):
                    with self.assertRaises(urllib.error.HTTPError) as denied:
                        self.request(base, path, token=TOKEN)
                    self.assertEqual(denied.exception.code, 401)
                with self.request(base, "/api/voice-comparison") as response:
                    self.assertEqual(json.load(response), catalogue)
                for model in ("f5", "qwen", "cosy"):
                    with self.request(
                        base, f"/api/voice-comparison/{model}/01-begruessung"
                    ) as response:
                        self.assertEqual(response.headers["Content-Type"], "audio/wav")
                        self.assertEqual(response.read(), b"RIFF-" + model.encode())
                for path in (
                    "private/01-begruessung",
                    "qwen/private",
                    "qwen/../../.env",
                    "../.env",
                    "qwen/04-pip",
                    "qwen/01-begruessung/extra",
                ):
                    with self.assertRaises(urllib.error.HTTPError) as missing:
                        self.request(base, "/api/voice-comparison/" + path)
                    self.assertEqual(missing.exception.code, 404)

    def test_comparison_reports_missing_catalogue_without_breaking_the_studio(self):
        handler = handler_factory(
            TOKEN, "http://127.0.0.1:11434", voice=TestVoice(), web_token=WEB_TOKEN
        )
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("interfaces.voice_playground.COMPARISON_SAMPLES", Path(folder)),
        ):
            with serving(handler) as base:
                with self.assertRaises(urllib.error.HTTPError) as missing:
                    self.request(base, "/api/voice-comparison")
                self.assertEqual(missing.exception.code, 503)
                with self.request(base, "/api/status") as response:
                    self.assertTrue(json.load(response)["ready"])

    def test_cosyvoice_gallery_is_authenticated_and_only_serves_allowlisted_samples(self):
        self.check_gallery("/api/cosyvoice-samples", "COSY_SAMPLES")

    def test_f5_gallery_is_authenticated_and_only_serves_allowlisted_samples(self):
        self.check_gallery("/api/f5-samples", "F5_SAMPLES")

    def check_gallery(self, endpoint, folder_constant):
        voice = TestVoice()
        handler = handler_factory(TOKEN, "http://127.0.0.1:11434", voice=voice, web_token=WEB_TOKEN)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("interfaces.voice_playground." + folder_constant, Path(folder)),
        ):
            root = Path(folder)
            (root / "samples.json").write_text(
                json.dumps(
                    {
                        "samples": {
                            "01-begruessung": {"text": "Da bist du ja."},
                            "private": {"text": "Must not be exposed"},
                        }
                    }
                )
            )
            (root / "01-begruessung.wav").write_bytes(b"RIFFtest-audio")
            (root / "private.wav").write_bytes(b"private")
            with serving(handler) as base:
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    self.request(base, endpoint, token=TOKEN)
                self.assertEqual(denied.exception.code, 401)
                with self.request(base, endpoint) as response:
                    data = json.load(response)
                self.assertEqual([item["id"] for item in data["samples"]], ["01-begruessung"])
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    self.request(base, endpoint + "/01-begruessung", token=TOKEN)
                self.assertEqual(denied.exception.code, 401)
                with self.request(base, endpoint + "/01-begruessung") as response:
                    self.assertEqual(response.headers["Content-Type"], "audio/wav")
                    self.assertEqual(response.read(), b"RIFFtest-audio")
                for name in ("private", "../../.env", "atlas_smith_voice"):
                    with self.assertRaises(urllib.error.HTTPError) as missing:
                        self.request(base, endpoint + "/" + name)
                    self.assertEqual(missing.exception.code, 404)

    def request(self, base, path, payload=None, token=WEB_TOKEN):
        return urllib.request.urlopen(
            urllib.request.Request(
                base + path,
                data=json.dumps(payload).encode() if payload is not None else None,
                headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
            ),
            timeout=3,
        )

    def test_page_and_status_share_existing_voice_and_require_web_token(self):
        voice = TestVoice()
        handler = handler_factory(TOKEN, "http://127.0.0.1:11434", voice=voice, web_token=WEB_TOKEN)
        with serving(handler) as base:
            with urllib.request.urlopen(base) as response:
                html = response.read().decode()
                self.assertIn("Text vorlesen", html)
                self.assertIn("Mit EVA sprechen", html)
                self.assertIn("Smith", html)
                self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
            with self.assertRaises(urllib.error.HTTPError) as denied:
                self.request(base, "/api/status", token=TOKEN)
            self.assertEqual(denied.exception.code, 401)
            with self.request(base, "/api/status") as response:
                status = json.load(response)
            self.assertTrue(status["ready"])
            self.assertFalse(status["busy"])
            self.assertNotIn(WEB_TOKEN, json.dumps(status))

    def test_direct_speech_emits_live_pcm_without_calling_the_llm(self):
        calls = []

        def model(*args):
            calls.append(args)
            raise AssertionError("Direct speech must not call a text model")

        voice = TestVoice()
        handler = handler_factory(
            TOKEN, "http://127.0.0.1:11434", voice=voice, web_token=WEB_TOKEN, event_source=model
        )
        with serving(handler) as base:
            with self.request(base, "/api/tts", {"message": "Alles bereit."}) as response:
                events = [json.loads(line) for line in response]
            self.assertEqual(calls, [])
            self.assertEqual(voice.last_text, "Alles bereit.")
            self.assertTrue(voice.buffer_response)
            self.assertEqual(events[-1]["type"], "done")
            pcm = next(event for event in events if event["type"] == "audio")
            self.assertEqual(pcm["sample_rate"], 24000)
            self.assertEqual(len(base64.b64decode(pcm["pcm"])), 4800)
            for value, code in (
                ({"message": "x" * 4001}, 413),
                ({"message": []}, 400),
                ({"message": "😊👨‍👩‍👧‍👦 !!!"}, 400),
                ({"message": " "}, 400),
            ):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    self.request(base, "/api/tts", value)
                self.assertEqual(error.exception.code, code)

    def test_website_and_desktop_share_the_same_request_lock(self):
        started, release = threading.Event(), threading.Event()

        def model(*_args):
            started.set()
            release.wait(3)
            yield {"type": "delta", "text": "Alles bereit."}
            yield {"type": "done"}

        voice = TestVoice()
        handler = handler_factory(
            TOKEN, "http://127.0.0.1:11434", voice=voice, web_token=WEB_TOKEN, event_source=model
        )
        failures = []
        with serving(handler) as base:

            def chat():
                try:
                    with self.request(base, "/desktop/chat", {"message": "Hallo"}, TOKEN) as r:
                        r.read()
                except Exception as exc:
                    failures.append(exc)

            worker = threading.Thread(target=chat)
            worker.start()
            try:
                self.assertTrue(started.wait(2))
                with self.request(base, "/api/status") as response:
                    self.assertTrue(json.load(response)["busy"])
                with self.assertRaises(urllib.error.HTTPError) as busy:
                    self.request(base, "/api/tts", {"message": "Test"})
                self.assertEqual(busy.exception.code, 409)
            finally:
                release.set()
                worker.join(timeout=3)
            self.assertEqual(failures, [])
            with self.request(base, "/api/status") as response:
                self.assertFalse(json.load(response)["busy"])
            with self.request(base, "/api/tts", {"message": "Jetzt frei."}) as r:
                self.assertIn(b'"type": "done"', r.read())

    def test_unavailable_voice_returns_a_clear_error_without_loading_another_worker(self):
        voice = TestVoice()
        voice.ready = False
        handler = handler_factory(TOKEN, "http://127.0.0.1:11434", voice=voice, web_token=WEB_TOKEN)
        with serving(handler) as base:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.request(base, "/api/tts", {"message": "Hallo"})
            self.assertEqual(error.exception.code, 503)
