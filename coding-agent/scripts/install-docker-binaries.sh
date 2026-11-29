#!/bin/bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
umask 077
test "$(uname -m)" = x86_64
command -v newuidmap newgidmap slirp4netns aa-exec >/dev/null
install -d -m 700 state state/docker-bin
download=$(mktemp -d)
trap 'rm -rf -- "$download"' EXIT
edition=29.10.1
source_url=https://download.docker.com/linux/static/stable/x86_64
for package in docker docker-rootless-extras; do
    curl -fsSL --retry 3 --output "$download/$package.tgz" "$source_url/$package-$edition.tgz"
done
(
    cd "$download"
    sha256sum -c <<'CHECKSUMS'
061642059fa7f2ed9b2f04a327a951cff4249585cf04b2661c2a6539197c9962  docker.tgz
11eb5fa9a88e5971e71713aa277dbd916b7d368c6625844cacffa1c42b8df60c  docker-rootless-extras.tgz
CHECKSUMS
)
for package in docker docker-rootless-extras; do
    tar --extract --gzip --no-same-owner --file "$download/$package.tgz" \
        --directory state/docker-bin --strip-components=1
done
aa-exec -p rootlesskit -- "$(pwd)/state/docker-bin/rootlesskit" --net=host -- /usr/bin/true
state/docker-bin/docker --version
