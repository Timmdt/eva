"""Local browser voice tests sharing the desktop bridge's existing TTS worker."""

from __future__ import annotations

import hmac
import json
from pathlib import Path

from desktop_agent.companion_protocol import prepare_turn, validate_payload
from voice.text_chunker import sanitize_for_speech
from voice.transport import voice_events

WEB_ROOT = Path(__file__).with_name("voice_web")
COSY_SAMPLES = Path(__file__).resolve().parents[1] / "data/benchmarks/cosyvoice3"
F5_SAMPLES = Path(__file__).resolve().parents[1] / "data/benchmarks/f5-tts-german"
COMPARISON_SAMPLES = Path(__file__).resolve().parents[1] / "data/benchmarks/voice-comparison"
COMPARISON_MODELS = frozenset({"f5", "qwen", "cosy"})
QUANTIZED_SAMPLES = (
    Path(__file__).resolve().parents[1] / "data/benchmarks/qwen-quantized/comparison"
)
QUANTIZED_MODELS = frozenset({"original", "bf16", "q8", "q4"})
COSY_SAMPLE_LABELS = {
    "01-begruessung": "Begrüßung",
    "02-fehleranalyse": "Fehleranalyse",
    "03-trockener-humor": "Trockener Humor",
    "04-pip": "Pip im Wald",
    "05-rechnen": "Temperaturen und Rechenzeichen",
    "06-durchgehend": "Längere Antwort",
    "07-textstream": "Antwort mit nachgereichtem Text",
}
F5_SAMPLE_LABELS = {
    name: label for name, label in COSY_SAMPLE_LABELS.items() if name != "07-textstream"
} | {"08-wiederholung": "Begrüßung erneut erzeugt · Vergleich der Stimme"}
COMPARISON_SAMPLE_IDS = frozenset(F5_SAMPLE_LABELS) - {"08-wiederholung"}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "media-src 'self' blob:; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


class VoicePlayground:
    def __init__(self, voice, busy, token, event_source, ollama_url, chat_model):
        self.voice, self.busy, self.token = voice, busy, token
        self.event_source = event_source
        self.ollama_url, self.chat_model = ollama_url, chat_model

    @staticmethod
    def reply(handler, status, value, content_type="application/json; charset=utf-8"):
        raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(raw)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Connection", "close")
        for key, value in SECURITY_HEADERS.items():
            handler.send_header(key, value)
        handler.end_headers()
        handler.close_connection = True
        handler.wfile.write(raw)

    def authorized(self, handler):
        supplied = handler.headers.get("Authorization", "").encode()
        if not self.token or not hmac.compare_digest(supplied, ("Bearer " + self.token).encode()):
            self.reply(handler, 401, {"error": "Zugangscode nicht akzeptiert."})
            return False
        return True

    def sample_gallery(self, handler, path, endpoint, folder, labels):
        if not self.authorized(handler):
            return True
        if path == endpoint:
            try:
                manifest = json.loads((folder / "samples.json").read_text())
            except (OSError, ValueError):
                manifest = {}
            entries = manifest.get("samples", {}) if isinstance(manifest, dict) else {}
            if not isinstance(entries, dict):
                entries = {}
            samples = []
            for name, label in labels.items():
                info = entries.get(name)
                if isinstance(info, dict) and (folder / (name + ".wav")).is_file():
                    samples.append({"id": name, "label": label, "text": info.get("text", "")})
            self.reply(handler, 200, {"samples": samples})
        else:
            name = path.removeprefix(endpoint + "/")
            file = folder / (name + ".wav")
            if name not in labels or not file.is_file():
                self.reply(handler, 404, {"error": "Diese Hörprobe ist nicht verfügbar."})
            else:
                self.reply(handler, 200, file.read_bytes(), "audio/wav")
        return True

    def get(self, handler):
        path = handler.path.split("?", 1)[0]
        comparison = next(
            (
                (prefix, folder, models)
                for prefix, folder, models in (
                    ("/api/voice-comparison", COMPARISON_SAMPLES, COMPARISON_MODELS),
                    ("/api/qwen-quantization", QUANTIZED_SAMPLES, QUANTIZED_MODELS),
                )
                if path == prefix or path.startswith(prefix + "/")
            ),
            None,
        )
        if comparison is not None:
            prefix, folder, models = comparison
            if not self.authorized(handler):
                return True
            if path == prefix:
                try:
                    catalogue = json.loads((folder / "catalogue.json").read_text())
                    if not isinstance(catalogue, dict) or not isinstance(
                        catalogue.get("samples"), list
                    ):
                        raise ValueError("Invalid catalogue")
                except (OSError, ValueError):
                    self.reply(
                        handler, 503, {"error": "Die Vergleichsproben sind noch nicht bereit."}
                    )
                else:
                    self.reply(handler, 200, catalogue)
            else:
                parts = path.removeprefix(prefix + "/").split("/")
                if (
                    len(parts) != 2
                    or parts[0] not in models
                    or parts[1] not in COMPARISON_SAMPLE_IDS
                ):
                    self.reply(handler, 404, {"error": "Diese Hörprobe ist nicht verfügbar."})
                    return True
                audio = folder / parts[0] / (parts[1] + ".wav")
                if not audio.is_file():
                    self.reply(handler, 404, {"error": "Diese Hörprobe ist nicht verfügbar."})
                else:
                    self.reply(handler, 200, audio.read_bytes(), "audio/wav")
            return True
        for endpoint, folder, labels in (
            ("/api/cosyvoice-samples", COSY_SAMPLES, COSY_SAMPLE_LABELS),
            ("/api/f5-samples", F5_SAMPLES, F5_SAMPLE_LABELS),
        ):
            if path == endpoint or path.startswith(endpoint + "/"):
                return self.sample_gallery(handler, path, endpoint, folder, labels)
        assets = {
            "/": "index.html",
            "/index.html": "index.html",
            "/app.js": "app.js",
            "/styles.css": "styles.css",
            "/vergleich": "comparison.html",
            "/vergleich/": "comparison.html",
            "/quantisierung": "comparison.html",
            "/quantisierung/": "comparison.html",
            "/comparison.js": "comparison.js",
            "/comparison.css": "comparison.css",
        }
        if path in assets:
            name = assets[path]
            asset = WEB_ROOT / name
            if not asset.is_file():
                self.reply(handler, 404, {"error": "Seite nicht gefunden."})
            else:
                content_type = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
                self.reply(
                    handler, 200, asset.read_bytes(), content_type[asset.suffix] + "; charset=utf-8"
                )
            return True
        if path == "/api/status":
            if self.authorized(handler):
                config = getattr(self.voice, "config", None)
                backend = getattr(config, "qwen_backend", "")
                variant = getattr(config, "qwen_ggml_variant", "q8").upper()
                self.reply(
                    handler,
                    200,
                    {
                        "name": "EVA",
                        "voice_name": "Smith",
                        "voice_backend": backend,
                        "voice_model_label": f"Qwen 1.7B · {variant} (Testbetrieb)"
                        if backend == "ggml"
                        else "Qwen · Smith-Stimme",
                        "language": "Deutsch",
                        "ready": bool(self.voice is not None and self.voice.ready),
                        "busy": self.busy.locked(),
                        "max_text_chars": 4000,
                        "audio_mode": getattr(
                            getattr(self.voice, "config", None), "qwen_audio_mode", "complete"
                        ),
                        "response_buffering": getattr(config, "response_buffering", True),
                        "sentence_group_min_sentences": getattr(
                            config, "sentence_group_min_sentences", 1
                        ),
                        "sentence_group_max_sentences": getattr(
                            config, "sentence_group_max_sentences", 0
                        ),
                    },
                )
            return True
        return False

    def post(self, handler):
        if handler.path not in {"/api/tts", "/api/chat"}:
            return False
        if not self.authorized(handler):
            return True
        try:
            if handler.headers.get("Transfer-Encoding"):
                raise ValueError("Content-Length erforderlich.")
            length = int(handler.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                self.reply(handler, 413, {"error": "Der Text ist zu lang oder leer."})
                return True
            payload = json.loads(handler.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Bitte einen Text eingeben.")
            message = payload.get("message")
            if not isinstance(message, str) or not message.strip():
                raise ValueError("Bitte einen Text eingeben.")
            message = message.strip()
            if len(message) > 4000:
                self.reply(handler, 413, {"error": "Bitte höchstens 4000 Zeichen eingeben."})
                return True
            if handler.path == "/api/tts" and not sanitize_for_speech(message):
                self.reply(
                    handler,
                    400,
                    {
                        "error": "Bitte Text mit Wörtern oder Zahlen eingeben. Emojis werden nicht vorgelesen."
                    },
                )
                return True
            turn = None
            if handler.path == "/api/chat":
                turn = prepare_turn(
                    validate_payload(
                        {
                            "message": message,
                            "history": payload.get("history", []),
                            "image": None,
                            "mode": "chat",
                        }
                    )
                )
        except (ValueError, TypeError, UnicodeDecodeError):
            self.reply(handler, 400, {"error": "Bitte eine gültige Textnachricht eingeben."})
            return True
        except OSError:
            handler.close_connection = True
            return True
        if self.voice is None or not self.voice.ready:
            self.reply(
                handler,
                503,
                {"error": "Die Stimme ist noch nicht bereit. Gleich erneut versuchen."},
            )
            return True
        if not self.busy.acquire(blocking=False):
            self.reply(handler, 409, {"error": "EVA antwortet gerade. Bitte kurz warten."})
            return True
        stream = None
        try:
            handler.send_response(200)
            handler.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Connection", "close")
            for key, value in SECURITY_HEADERS.items():
                handler.send_header(key, value)
            handler.end_headers()
            handler.close_connection = True
            source = (
                iter([{"type": "delta", "text": message}, {"type": "done"}])
                if turn is None
                else self.event_source(self.ollama_url, self.chat_model, turn)
            )
            stream = voice_events(
                source,
                self.voice,
                synthesize=True,
                buffer_response=True if turn is None else None,
            )
            for event in stream:
                handler.write_event(event)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except (OSError, ValueError, RuntimeError):
            try:
                handler.write_event(
                    {
                        "type": "error",
                        "error": "Die Ausgabe wurde unterbrochen. Bitte erneut versuchen.",
                    }
                )
            except OSError:
                pass
        finally:
            if stream is not None:
                stream.close()
            self.busy.release()
        return True
