#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# flatpak.sh HASH: vitrine's Mesa for Flatpak apps (guest/build-flatpak.sh,
# as vitrine's Builds window runs it) into $WORK/out/flatpak/: flatpak.tar
# (its OSTree repository, unsigned, and its branches file), its sources
# (sources.tar.xz: what BuildStream built it from, with vitrine's patches) and
# meta.
set -euo pipefail
hash=$1
V=$VITRINE W=$WORK
FLATPAK_DIR=$W/flatpak CACHE_DIR=$W/fcache JOBS=$(nproc) MEMORY=${MEMORY:-12g} \
	bash "$V/guest/build-flatpak.sh" --force || { tail -n 60 "$W/flatpak.log"; exit 1; }
out=$W/out/flatpak
mkdir -p "$out"
tar -C "$W/flatpak" -cf "$out/flatpak.tar" repo branches
# the sources of what the extension holds (its run-time elements), from the
# checkout build-flatpak.sh patched, in its image
image=$(sed -n 's/^image=//p' "$V/guest/flatpak/branches.conf" | head -n 1)
branch=$(sed -n 's/^\[\([0-9.]*\)\]$/\1/p' "$V/guest/flatpak/branches.conf" | head -n 1)
podman run --rm --privileged --security-opt label=disable \
	-v "$W/fcache/buildstream:/root/.cache/buildstream" -v "$W/fcache/fdsdk-$branch:/src" -v "$out:/out" -w /src \
	"registry.gitlab.com/freedesktop-sdk/infrastructure/freedesktop-sdk-docker-images/$image" \
	bst --no-colors source checkout --deps run --compression xz --tar /out/sources.tar.xz \
	flatpak-images/mesa-extra.bst
echo "hash $hash" > "$out/meta"
ls -la "$out"
