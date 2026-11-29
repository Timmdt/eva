from contextlib import closing, contextmanager
import http.client
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import socketserver
import threading
from time import monotonic

from .process import Failure

CHAT_PATH = "/v1/chat/completions"
MAX_REQUEST = 512 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
CHAT_FIELDS = ("messages", "tools", "tool_choice", "temperature", "top_p", "stop")
MESSAGE_FIELDS = ("role", "content", "name", "tool_calls", "tool_call_id", "reasoning", "reasoning_content")


def text_messages(messages):
    clean = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in {
            "system", "developer", "user", "assistant", "tool",
        }:
            raise ValueError("Invalid message role.")
        item = {key: message[key] for key in MESSAGE_FIELDS if key in message}
        content = item.get("content")
        if isinstance(content, list):
            if not all(isinstance(part, dict) and part.get("type") == "text"
                       and isinstance(part.get("text"), str) for part in content):
                raise ValueError("Only text content is supported.")
            item["content"] = [{"type": "text", "text": part["text"]} for part in content]
        elif content is not None and not isinstance(content, str):
            raise ValueError("Only text content is supported.")
        clean.append(item)
    return clean


def ollama_json(settings, path, *, payload=None, timeout=12):
    return ollama_request(settings.model["port"], path, payload=payload, timeout=timeout)


def ollama_request(port, path, *, payload=None, timeout=12):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    with closing(conn):
        if payload is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, body=json.dumps(payload), headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise Failure(f"Ollama returned HTTP {response.status} for {path}.")
        return json.loads(response.read(MAX_RESPONSE))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def reply(self, status, data):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, TimeoutError, ConnectionResetError):
            pass

    def error(self, status, message):
        self.reply(status, json.dumps({"error": {"message": message}}).encode())

    def do_POST(self):
        server = self.server
        if self.path != CHAT_PATH:
            self.error(404, "Only local chat completion is available.")
            return
        try:
            count = int(self.headers["Content-Length"])
            if not 0 < count <= MAX_REQUEST:
                raise ValueError
            data = json.loads(self.rfile.read(count))
            if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
                raise ValueError
            data["messages"] = text_messages(data["messages"])
            if not isinstance(data.get("tools", []), list) or not all(
                isinstance(tool, dict) and tool.get("type") == "function"
                and isinstance(tool.get("function"), dict) for tool in data.get("tools", [])
            ):
                raise ValueError
            if data.get("stream"):
                raise ValueError
            limits = server.settings.model
            requested = data.get("max_completion_tokens", data.get("max_tokens", limits["output_tokens"]))
            if type(requested) is not int or requested <= 0:
                raise ValueError
        except (TypeError, ValueError, TimeoutError):
            self.error(400, "Invalid or oversized chat request.")
            return

        if not server.forward.acquire(blocking=False):
            self.error(429, "A local inference request is active.")
            return
        conn = None
        try:
            if server.calls >= limits["max_calls"] or monotonic() >= server.deadline:
                self.error(429, "Inference budget exhausted.")
                return
            server.calls += 1
            payload = {key: data[key] for key in CHAT_FIELDS if key in data}
            payload.update(model=limits["name"], max_tokens=min(requested, limits["output_tokens"]), stream=False)
            timeout = max(1, min(limits["timeout_seconds"], server.deadline - monotonic()))
            conn = http.client.HTTPConnection("127.0.0.1", limits["port"], timeout=timeout)
            conn.request("POST", CHAT_PATH, body=json.dumps(payload),
                         headers={"Content-Type": "application/json"})
            res = conn.getresponse()
            if res.status != 200:
                self.error(502, f"Local inference returned HTTP {res.status}.")
                return
            body = res.read(MAX_RESPONSE + 1)
            if len(body) > MAX_RESPONSE:
                self.error(502, "Local inference response exceeded its limit.")
                return
            usage = json.loads(body).get("usage", {})
            if usage.get("prompt_tokens", 0) >= limits["context_tokens"] - limits["output_tokens"]:
                self.error(400, "Prompt exceeded the configured context budget.")
                return
            server.usage.append(usage)
            self.reply(200, body)
        except (OSError, ValueError, http.client.HTTPException):
            self.error(502, "Local inference failed or timed out.")
        finally:
            if conn is not None:
                conn.close()
            server.forward.release()


class Broker(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 4
    # A handler slot also covers clients that connect without sending a request.
    slots = threading.BoundedSemaphore(4)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


@contextmanager
def broker(settings, path: Path, deadline):
    with Broker(str(path), Handler) as server:
        server.settings = settings
        server.deadline = deadline
        server.forward = threading.Lock()
        server.calls = 0
        server.usage = []
        path.chmod(0o666)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            path.unlink(missing_ok=True)
