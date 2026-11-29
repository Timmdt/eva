"""Token-protected Ollama bridge. Runs on EVA's host, never on the capture PC."""

from __future__ import annotations

import argparse
import hmac
import json
import os
import threading
import urllib.error
import urllib.request
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .companion_protocol import (
    DEFAULT_MODEL,
    MAX_BODY,
    model_messages,
    prepare_turn,
    validate_payload,
    validate_url,
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def model_options(*, image: bool = False) -> dict:
    """Limit GPU layers separately for chat and vision, preserving the legacy setting."""
    options = {"num_ctx": int(os.getenv("EVA_COMPANION_NUM_CTX", "8192"))}
    key = "EVA_COMPANION_VISION_NUM_GPU" if image else "EVA_COMPANION_CHAT_NUM_GPU"
    layers = os.getenv(key, os.getenv("EVA_COMPANION_NUM_GPU", "")).strip()
    if layers:
        options["num_gpu"] = int(layers)
    return options


def ollama_events(url: str, model: str, payload: dict):
    options = {
        **model_options(image=payload["image"] is not None),
        "num_predict": 160 if payload["mode"] == "observe" else 1024,
        "temperature": 0.15 if payload["image"] else 0.3,
    }
    request = urllib.request.Request(
        url + "/api/chat",
        data=json.dumps(
            {
                "model": model,
                "messages": model_messages(payload),
                "stream": True,
                "keep_alive": "30s"
                if payload["image"]
                else os.getenv("EVA_COMPANION_KEEP_ALIVE", "5m"),
                "options": options,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=180) as response:
        for line in response:
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("error"):
                raise RuntimeError(
                    "Ollama konnte die Antwort nicht erzeugen; Modell und Serverlog prüfen."
                )
            content = event.get("message", {}).get("content", "")
            if content:
                yield {"type": "delta", "text": content}
            if event.get("done"):
                yield {"type": "done"}
                return
    raise RuntimeError("Ollama hat die Antwort vorzeitig beendet.")


def warm_chat_model(url: str, model: str):
    """Load the text model once without generating a response or saving a conversation."""
    options = model_options()
    request = urllib.request.Request(
        validate_url(url) + "/api/generate",
        data=json.dumps(
            {
                "model": model,
                "prompt": "",
                "stream": False,
                "options": options,
                "keep_alive": os.getenv("EVA_COMPANION_KEEP_ALIVE", "5m"),
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=180) as response:
        result = json.loads(response.read(262144))
    if result.get("error") or not result.get("done"):
        raise RuntimeError("Textmodell konnte nicht vorgeladen werden.")


def handler_factory(
    token: str,
    ollama_url: str,
    model: str = DEFAULT_MODEL,
    event_source=ollama_events,
    *,
    chat_model: str | None = None,
    voice=None,
    web_token: str | None = None,
    busy=None,
):
    if len(token) < 32 or token.startswith("CHANGE_ME") or not token.isascii():
        raise ValueError(
            "EVA_COMPANION_TOKEN benötigt mindestens 32 ASCII-Zeichen (zufällig erzeugen)."
        )
    ollama_url = validate_url(ollama_url)
    chat_model = chat_model or model
    if busy is None:
        busy = threading.Lock()
    playground = None
    if web_token:
        from interfaces.voice_playground import VoicePlayground

        playground = VoicePlayground(voice, busy, web_token, event_source, ollama_url, chat_model)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        # Limits slow or incomplete request bodies and idle keep-alive sockets.
        timeout = 15

        def reply(self, status: int, payload: dict):
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(raw)

        def authorized(self):
            supplied = self.headers.get("Authorization", "").encode("utf-8")
            if not hmac.compare_digest(supplied, ("Bearer " + token).encode("ascii")):
                self.reply(401, {"error": "Zugriff verweigert. Token prüfen."})
                return False
            return True

        def do_GET(self):
            if playground is not None and playground.get(self):
                return
            if not self.authorized():
                return
            if self.path != "/desktop/status":
                self.reply(404, {"error": "Unbekannter Endpunkt."})
                return
            # Connectivity check is deliberately independent from model loading.
            self.reply(
                200,
                {
                    "name": "EVA",
                    "model": model,
                    "vision_model": model,
                    "chat_model": chat_model,
                    "protocol": 1,
                    "audio_streaming": bool(voice is not None and voice.ready),
                    "chat_gpu_layers": model_options().get("num_gpu", -1),
                    "vision_gpu_layers": model_options(image=True).get("num_gpu", -1),
                },
            )

        def do_POST(self):
            if playground is not None and playground.post(self):
                return
            if not self.authorized():
                return
            if self.path != "/desktop/chat":
                self.reply(404, {"error": "Unbekannter Endpunkt."})
                return
            if self.headers.get("Transfer-Encoding"):
                self.reply(400, {"error": "Content-Length erforderlich."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    self.reply(413, {"error": "Anfrage ist zu groß oder leer."})
                    return
                payload = prepare_turn(validate_payload(json.loads(self.rfile.read(length))))
            except (ValueError, UnicodeDecodeError):
                self.reply(400, {"error": "Ungültige Nachricht, Verlauf oder JPEG-Bild."})
                return
            except (OSError, TimeoutError):
                self.close_connection = True
                return
            if not busy.acquire(blocking=False):
                self.reply(409, {"error": "EVA antwortet gerade. Gleich erneut versuchen."})
                return
            events = None
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                try:
                    selected_model = model if payload["image"] is not None else chat_model
                    events = event_source(ollama_url, selected_model, payload)
                    if voice is not None and payload["mode"] == "chat":
                        from voice.transport import voice_events

                        events = voice_events(events, voice, synthesize=True)
                    for event in events:
                        self.write_event(event)
                except urllib.error.HTTPError as exc:
                    self.write_event(
                        {
                            "type": "error",
                            "error": (
                                f"Ollama meldet HTTP {exc.code}. Ist das Modell {selected_model} installiert?"
                            ),
                        }
                    )
                except (OSError, ValueError, RuntimeError):
                    self.write_event(
                        {
                            "type": "error",
                            "error": (
                                "Modellserver nicht bereit oder Antwort abgebrochen. Ollama und Modell prüfen."
                            ),
                        }
                    )
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
            finally:
                close = getattr(events, "close", None)
                if callable(close):
                    close()
                busy.release()

        def write_event(self, event):
            self.wfile.write(json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n")
            self.wfile.flush()

        def log_message(self, *_args):
            # Neither screenshots nor chat contents or tokens enter HTTP logs.
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description="EVA Desktop-Bridge für den EVA-Rechner")
    parser.add_argument(
        "--env-file", type=Path, default=Path(__file__).resolve().parents[1] / ".env"
    )
    args = parser.parse_args()
    from core.env_loader import load_env_file

    load_env_file(args.env_file)
    token = os.getenv("EVA_COMPANION_TOKEN", "").strip()
    host = os.getenv("EVA_COMPANION_HOST", "127.0.0.1")
    port = int(os.getenv("EVA_COMPANION_PORT", "8766"))
    model = os.getenv("EVA_COMPANION_MODEL", DEFAULT_MODEL)
    chat_model = os.getenv("EVA_COMPANION_CHAT_MODEL", os.getenv("EVA_MODEL", model))
    from voice import VoiceService

    voice = VoiceService()
    if voice.enabled:
        voice.start(wait=True)
    ollama_url = os.getenv("EVA_COMPANION_OLLAMA_URL", "http://127.0.0.1:11434")
    if os.getenv("EVA_COMPANION_WARMUP", "false").lower() in {"true", "1", "yes"}:
        try:
            warm_chat_model(ollama_url, chat_model)
        except (OSError, ValueError, RuntimeError):
            print("Textmodell noch nicht bereit; erneuter Versuch bei der nächsten Nachricht.")
    busy = threading.Lock()
    handler = handler_factory(
        token,
        ollama_url,
        model,
        chat_model=chat_model,
        voice=voice,
        web_token=os.getenv("EVA_WEB_TOKEN", "").strip()
        if os.getenv("EVA_WEB_ENABLED", "false").lower() in {"true", "1", "yes"}
        else None,
        busy=busy,
    )
    socket_path = os.getenv("EVA_COMPANION_GPU_SOCKET")
    with ThreadingHTTPServer((host, port), handler) as server, ExitStack() as control:
        if socket_path:
            from .gpu_pause import gpu_control

            try:
                control.enter_context(gpu_control(Path(socket_path), voice, busy))
            except (OSError, ValueError) as exc:
                print(f"EVA-GPU-Steuerung konnte nicht gestartet werden ({exc}).", flush=True)
        print(
            f"EVA Bridge auf {host}:{port}, Chat {chat_model}, Vision {model}. Beenden: Strg+C.",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            control.close()
            voice.shutdown()


if __name__ == "__main__":
    main()
