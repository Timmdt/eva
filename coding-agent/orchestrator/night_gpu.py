"""Free selected services' models before a scheduled batch and restore voice after it."""

from contextlib import closing, contextmanager
import http.client
import socket
from time import monotonic, sleep

from .broker import ollama_request
from .process import Failure, capture, command

SYSTEMCTL = ["/usr/bin/systemctl", "--user", "--no-pager"]
HTTP_ERRORS = (OSError, ValueError, KeyError, http.client.HTTPException, Failure)
COMPANION_START_LIMIT = 240


def limited(deadline, maximum):
    left = deadline - monotonic()
    if left <= 0:
        raise Failure("GPU preparation time budget exhausted.")
    return min(left, maximum)


def unload_models(port, deadline, *, only=None):
    def running():
        response = ollama_request(port, "/api/ps", timeout=limited(deadline, 8))
        return {item["name"] or item["model"] for item in response["models"]}

    names = running()
    if only is not None:
        names.intersection_update(only)
    for name in sorted(names):
        ollama_request(port, "/api/generate", payload={"model": name, "keep_alive": 0, "stream": False},
                       timeout=limited(deadline, 8))
    while names and running() & names:
        sleep(limited(deadline, 0.2))
    if names:
        print(f"GPU prep: unloaded on Ollama {port}: {', '.join(sorted(names))}", flush=True)
    return names


def connect_voice(settings, deadline):
    path = settings.night_gpu["voice_socket"]
    unit = settings.night_gpu.get("companion_unit")
    marker = settings.state / "eva-companion-gpu-activated"
    # A running older Companion needs one restart to load its socket configuration.
    activate = unit and not marker.exists()
    restarting = False
    startup_deadline = min(deadline, monotonic() + COMPANION_START_LIMIT)
    while True:
        conn = socket.socket(socket.AF_UNIX)
        try:
            conn.settimeout(limited(startup_deadline, 2))
            conn.connect(path)
        except (FileNotFoundError, ConnectionRefusedError):
            conn.close()
            if activate:
                status, _, _ = capture([*SYSTEMCTL, "is-active", "--quiet", unit],
                                       limited(startup_deadline, 8))
                if status:
                    raise Failure(f"{unit} is not active.")
                command([*SYSTEMCTL, "restart", "--no-block", unit],
                        seconds=limited(startup_deadline, 8))
                marker.touch()
                activate = False
                restarting = True
                print(f"GPU prep: reloading {unit} to activate model control", flush=True)
            elif not restarting:
                raise
            sleep(limited(startup_deadline, 1))
        except BaseException:
            conn.close()
            raise
        else:
            if unit:
                marker.touch()
            return conn


def gpu_note(message):
    print(f"GPU prep: {message}", flush=True)


@contextmanager
def night_gpu(settings, deadline):
    rules = settings.night_gpu
    if not rules.get("voice_socket") and not rules.get("ollama_ports"):
        yield
        return

    if not rules.get("voice_socket"):
        try:
            for port in rules.get("ollama_ports", []):
                unload_models(port, min(deadline, monotonic() + 20))
        except HTTP_ERRORS as exc:
            gpu_note(f"existing Ollama could not be cleared ({exc})")
        yield
        return

    try:
        conn = connect_voice(settings, deadline)
    except (Failure, OSError) as exc:
        gpu_note(f"EVA lease unavailable ({exc}); starting the task with shared GPU memory")
        yield
        return
    with closing(conn), conn.makefile("rwb") as stream:
        paused = False
        try:
            conn.settimeout(limited(deadline, 15))
            stream.write(b"pause\n")
            stream.flush()
            if stream.readline(24) != b"paused\n":
                raise Failure("EVA is busy or did not confirm model release.")
            paused = True
            gpu_note("EVA voice model released")
            for port in rules.get("ollama_ports", []):
                unload_models(port, min(deadline, monotonic() + 20))
        except HTTP_ERRORS as exc:
            gpu_note(f"GPU preparation incomplete ({exc})")

        try:
            yield
        finally:
            if paused:
                try:
                    unload_models(settings.model["port"], monotonic() + 20,
                                  only={settings.model["name"]})
                    conn.settimeout(15)
                    stream.write(b"resume\n")
                    stream.flush()
                    if stream.readline(24) != b"resumed\n":
                        raise Failure("EVA did not confirm voice restart.")
                    gpu_note("EVA GPU lease released")
                except HTTP_ERRORS as exc:
                    gpu_note(f"immediate voice restoration unavailable ({exc}); closing EVA lease")
