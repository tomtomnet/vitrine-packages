#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# prepare-runner.sh: a GitHub runner (Ubuntu) ready for vitrine's builds:
# disk space, a work folder ($WORK), and rootless podman that can cap a
# container's memory (a user session of systemd, which delegates the memory
# controller) and run BuildStream's sandbox inside (user namespaces).
set -euo pipefail
work=${WORK:-/mnt/work}
df -h / /mnt
# the runner's preinstalled toolchains vitrine's builds do not use
sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache \
	/usr/local/share/boost /usr/share/swift /usr/local/julia* /opt/az /usr/local/share/powershell
sudo mkdir -p "$work"
sudo chown "$(id -u):$(id -g)" "$work"
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0 > /dev/null 2>&1 || true
sudo loginctl enable-linger "$(id -un)"
uid=$(id -u)
for _ in $(seq 50); do
	[ -S "/run/user/$uid/bus" ] && break
	sleep 0.2
done
{
	echo "XDG_RUNTIME_DIR=/run/user/$uid"
	echo "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus"
} >> "${GITHUB_ENV:-/dev/null}"
export XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus
podman --version
podman info --format '{{.Host.CgroupManager}} {{.Host.CgroupsVersion}} {{.Store.GraphRoot}}'
# the memory cap the build scripts set
podman run --rm --memory=1g registry.fedoraproject.org/fedora-minimal:latest true
df -h / /mnt
nproc
free -g
