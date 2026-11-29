import os
from pathlib import Path
import selectors
import signal
import subprocess
from time import monotonic


class Failure(RuntimeError):
    pass


class JobCancelled(Failure):
    pass


def capture(argv, seconds, *, cwd=None, env=None, stdout=None, stderr=None,
            output_limit=1024 * 1024, error_limit=2 * 1024 * 1024, tick=None):
    """Capture bounded stdout and stderr, and reap the local process on cancellation."""
    deadline = monotonic() + seconds
    output = bytearray()
    err = bytearray()
    with subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=True) as proc, selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ, (output, output_limit, stdout))
        selector.register(proc.stderr, selectors.EVENT_READ, (err, error_limit, stderr))
        try:
            while selector.get_map():
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise Failure(f"Timeout after {seconds:.0f} seconds.")
                if tick is not None:
                    tick()
                for key, _ in selector.select(min(remaining, 0.25)):
                    part = os.read(key.fd, 65536)
                    if not part:
                        selector.unregister(key.fileobj)
                        continue
                    buffered, limit, sink = key.data
                    if len(buffered) + len(part) > limit:
                        raise Failure("Process exceeded its output limit.")
                    buffered.extend(part)
                    if sink is not None:
                        sink.write(part)
                        sink.flush()
            try:
                status = proc.wait(timeout=max(0.01, deadline - monotonic()))
            except subprocess.TimeoutExpired as exc:
                raise Failure(f"Timeout after {seconds:.0f} seconds.") from exc
            return status, bytes(output), bytes(err)
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise


def command(argv, *, seconds=30, env=None, cwd=None):
    status, out, err = capture(argv, seconds, cwd=cwd, env=env)
    if status:
        raise Failure(f"{Path(argv[0]).name} exited {status}: {err.decode(errors='replace').strip()[:2000]}")
    return out
