#!/bin/bash
# Installs or updates gVisor in /opt/gvisor. Does nothing if the newest version is there already.
set -euo pipefail

RELEASE="https://storage.googleapis.com/gvisor/releases/release/latest/$(uname -m)/gvisor.tar.zstd"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

curl -fsSL "$RELEASE.sha512" -o "$work/gvisor.tar.zstd.sha512"
if cmp -s "$work/gvisor.tar.zstd.sha512" /opt/gvisor/installed.sha512; then
    echo "gVisor is up to date."
    exit 0
fi
curl -fsSL "$RELEASE" -o "$work/gvisor.tar.zstd"
(cd "$work" && sha512sum --check --quiet gvisor.tar.zstd.sha512)
mkdir "$work/new"
tar --zstd -xf "$work/gvisor.tar.zstd" -C "$work/new" --no-same-owner
chmod 755 "$work/new"
cp "$work/gvisor.tar.zstd.sha512" "$work/new/installed.sha512"
rm -rf /opt/gvisor
mv "$work/new" /opt/gvisor
echo "Installed $(/opt/gvisor/runsc --version | head -n 1)."
