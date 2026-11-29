FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime-base
RUN apt-get update \
    && apt-get install -y --no-install-recommends git bash ca-certificates tmux ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 65532 agent \
    && useradd --uid 65532 --gid 65532 --home-dir /work/home --shell /bin/bash agent

FROM runtime-base AS dependencies
COPY requirements.lock /build/requirements.lock
COPY wheelhouse /build/wheelhouse
RUN python -m pip install --no-index --find-links=/build/wheelhouse --require-hashes \
        --prefix /opt/agent-deps -r /build/requirements.lock

FROM runtime-base
COPY --from=dependencies /opt/agent-deps /usr/local
COPY worker.py /opt/agent/worker.py
ENV HOME=/work/home TMPDIR=/tmp XDG_CACHE_HOME=/work/cache \
    GIT_TERMINAL_PROMPT=0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    LITELLM_LOCAL_MODEL_COST_MAP=True DO_NOT_TRACK=1 OTEL_SDK_DISABLED=true OPENHANDS_SUPPRESS_BANNER=1
USER 65532:65532
WORKDIR /work
ENTRYPOINT ["python", "-I", "-B", "-u", "/opt/agent/worker.py"]
