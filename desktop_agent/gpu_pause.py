"""Private control socket for reserving the GPU for a scheduled coding run."""

from contextlib import closing, contextmanager
import logging
import os
import socket
import socketserver
import stat
from subprocess import SubprocessError
from threading import Event, Thread

logger = logging.getLogger(__name__)
# Allow the coding Ollama runner's two-minute keep-alive to expire after a crash.
ABANDONED_LEASE_DELAY = 130


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            request = self.rfile.readline(24)
            if request == b"status\n":
                self.wfile.write(b"ready\n")
            elif request == b"pause\n":
                self.pause()
        except OSError:
            pass

    def pause(self):
        voice, busy = self.server.voice, self.server.busy
        if not busy.acquire(blocking=False):
            self.wfile.write(b"busy\n")
            return
        restore = voice.ready
        paused = False
        graceful = False
        restore_ok = True
        try:
            try:
                voice.unload()
            except (OSError, RuntimeError, SubprocessError) as exc:
                logger.error("EVA-Sprachmodell konnte nicht entladen werden (%s).", exc)
                self.wfile.write(b"error\n")
                return
            paused = True
            self.wfile.write(b"paused\n")
            self.request.settimeout(None)
            graceful = self.rfile.readline(24) == b"resume\n"
        finally:
            try:
                if restore:
                    if paused and not graceful:
                        self.server.stopping.wait(ABANDONED_LEASE_DELAY)
                    if not self.server.stopping.is_set():
                        try:
                            restore_ok = voice.start(wait=False)
                        except (OSError, RuntimeError, SubprocessError):
                            restore_ok = False
                        if not restore_ok:
                            logger.error("EVA-Sprachmodell konnte nicht neu gestartet werden.")
            finally:
                busy.release()
        if graceful:
            self.wfile.write(b"resumed\n" if restore_ok else b"voice-error\n")


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


@contextmanager
def gpu_control(path, voice, busy):
    parent = path.parent.stat()
    if parent.st_uid != os.getuid() or parent.st_mode & 0o077:
        raise ValueError("EVA GPU control requires a private runtime directory.")
    try:
        entry = path.lstat()
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISSOCK(entry.st_mode) or entry.st_uid != os.getuid():
            raise ValueError("EVA GPU control path is already occupied.")
        with closing(socket.socket(socket.AF_UNIX)) as probe:
            probe.settimeout(0.5)
            try:
                probe.connect(str(path))
            except ConnectionRefusedError:
                path.unlink()
            else:
                raise ValueError("EVA GPU control is already running.")

    with Server(str(path), Handler) as server:
        server.voice, server.busy = voice, busy
        server.stopping = Event()
        path.chmod(0o600)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.stopping.set()
            server.shutdown()
            thread.join()
            path.unlink(missing_ok=True)
