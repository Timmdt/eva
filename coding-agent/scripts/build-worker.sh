#!/bin/bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
runtime="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
docker_bin=$(command -v docker || true)
if [[ -x state/docker-bin/docker ]]; then
    docker_bin=state/docker-bin/docker
fi
: "${docker_bin:?Install the Docker CLI first.}"
export DOCKER_CONFIG="$(pwd)/state/docker-cli"
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT
cp docker/{Dockerfile,requirements.lock,worker.py,.dockerignore} "$context/"
python3 -m pip download --disable-pip-version-check --no-deps --require-hashes \
    --index-url https://pypi.org/simple --dest "$context/wheelhouse" -r "$context/requirements.lock"
"$docker_bin" --host "unix://$runtime/coding-agent-docker.sock" \
    build --tag coding-agent-worker:1.64.1 "$context"
