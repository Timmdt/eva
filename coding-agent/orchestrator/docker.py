import json
from pathlib import Path
import stat
import threading
from time import monotonic

from .process import Failure, capture, command


class CleanupFailure(Failure):
    pass


class Docker:
    def __init__(self, settings):
        self.rules = settings.worker
        sock = Path(self.rules["docker_socket"])
        try:
            meta = sock.stat()
        except FileNotFoundError:
            raise Failure(f"Rootless Docker socket missing: {sock}") from None
        if not stat.S_ISSOCK(meta.st_mode):
            raise Failure("The configured Docker endpoint must be a local Unix socket.")
        self.env = {"PATH": "/usr/local/bin:/usr/bin:/bin",
                    "DOCKER_CONFIG": str(settings.state / "docker-cli")}
        self.env["PATH"] = f"{settings.state / 'docker-bin'}:{self.env['PATH']}"
        self.argv = ["docker", "--host", f"unix://{sock}"]
        try:
            info = json.loads(self.call("info", "--format", "{{json .}}"))
        except FileNotFoundError:
            raise Failure("Docker CLI missing.") from None
        if (info["CgroupVersion"] != "2" or info["CgroupDriver"] != "systemd"
                or not any("name=rootless" in opt for opt in info["SecurityOptions"] or [])
                or not all(info.get(key) for key in ("MemoryLimit", "SwapLimit", "PidsLimit", "CpuCfsQuota"))):
            raise Failure("Docker requires rootless mode, systemd/cgroup v2 and CPU, RAM, swap and PID controllers.")
        self.image = self.call("image", "inspect", "--format", "{{.Id}}", self.rules["image"]).decode().strip()

    def call(self, *args, seconds=20):
        return command([*self.argv, *args], env=self.env, seconds=seconds)

    def cleanup(self, prefix):
        raw = self.call("ps", "-a", "--filter", f"label=local.coding-agent.job={prefix}",
                        "--format", "{{.ID}}")
        ids = raw.decode().splitlines()
        if ids:
            self.call("rm", "-f", *ids)

    def run(self, name, mode, inputs, *, seconds, log, execution, tick=None):
        mib = self.rules["memory_mib"]
        job = name.rsplit("-", 1)[0]
        options = [
            "--name", name, "--label", f"local.coding-agent.job={job}", "--pull=never",
            "--network=none", "--security-opt=no-new-privileges", "--cap-drop=ALL",
            "--read-only", "--init", "--user=65532:65532", "--cgroupns=private",
            "--env=GIT_PAGER=cat", "--env=PAGER=cat",
            f"--memory={mib}m", f"--memory-swap={mib}m", f"--cpus={self.rules['cpus']}",
            f"--pids-limit={self.rules['pids']}", "--log-driver=none",
            "--ulimit", "nofile=2048:2048", "--ulimit", "core=0:0",
            "--tmpfs", f"/work:rw,nosuid,nodev,size={self.rules['workspace_mib']}m,mode=1777",
            "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=128m,mode=1777",
        ]
        if inputs is not None:
            if "," in str(inputs):
                raise Failure("The workspace path cannot contain a comma.")
            options += ["--mount", f"type=bind,source={inputs},target=/input,readonly"]

        stop_stats = threading.Event()
        sampling = threading.Thread(
            target=self.sample, args=(name, stop_stats, execution["samples"]), daemon=True,
        )
        start = monotonic()
        try:
            self.call("create", *options, self.image, mode)
            sampling.start()
            with log.open("wb") as stream:
                error_sink = stream
                output_sink = None if mode == "agent" else stream
                status, stdout, stderr = capture(
                    [*self.argv, "start", "--attach", name], max(0.01, seconds - (monotonic() - start)),
                    env=self.env, stderr=error_sink, stdout=output_sink,
                    output_limit=1024 * 1024, error_limit=4 * 1024 * 1024, tick=tick,
                )
            execution["client_exit_code"] = status
            actual = json.loads(self.call("inspect", "--format", "{{json .State}}", name))
            execution.update(exit_code=actual["ExitCode"], oom=actual["OOMKilled"])
            if actual["Status"] != "exited" or status != actual["ExitCode"]:
                raise Failure(f"The container did not complete normally: {actual['Status']}.")
            if status:
                ending = (stderr or stdout).decode(errors="replace").strip().splitlines()[-6:]
                raise Failure(f"{mode} exited {status}: {' '.join(ending)[:650]}")
            return stdout
        finally:
            execution["seconds"] = round(monotonic() - start, 2)
            stop_stats.set()
            try:
                self.cleanup(job)
            except Failure as exc:
                raise CleanupFailure(f"Container cleanup failed: {exc}") from exc
            finally:
                if sampling.ident is not None:
                    sampling.join(timeout=5)

    def sample(self, name, stop, samples):
        while not stop.wait(8):
            try:
                stats = self.call("stats", "--no-stream", "--format", "{{json .}}", name, seconds=4)
                data = json.loads(stats)
                samples.append({"cpu": data["CPUPerc"], "memory": data["MemUsage"]})
            except (Failure, ValueError, KeyError):
                pass
