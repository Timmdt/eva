#!/bin/bash
set -euo pipefail
production="$HOME/opt/eva-main/coding-agent"
state="$HOME/opt/eva/coding-agent/state"
if [[ ! -d "$production" ]]; then
    printf '%s\n' 'Lege zuerst den main-Checkout in ~/opt/eva-main an.' >&2
    exit 1
fi
cd "$production"
/bin/sh scripts/require-main
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
install -d -m 700 "$state" "$state/models"
install -d "$unit_dir"
install -m 644 config/coding-agent-*.service config/coding-agent-worker.timer "$unit_dir/"
install -d "$unit_dir/eva-companion.service.d"
install -m 644 config/eva-companion-gpu.conf "$unit_dir/eva-companion.service.d/70-coding-agent-gpu.conf"
systemctl --user daemon-reload
systemctl --user enable --now coding-agent-docker.service coding-agent-ollama.service
if [[ ${1:-} == --schedule ]]; then
    scripts/coding-agent --state "$state" doctor
    scripts/coding-agent --state "$state" verify-isolation
    systemctl --user enable --now coding-agent-worker.timer
fi
