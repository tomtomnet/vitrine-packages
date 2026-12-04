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
# the sources of what the extension holds, from the checkout build-flatpak.sh
# patched, in its image: the elements built into it (Mesa with vitrine's
# patches, libdrm) and those it copies (LLVM, the SPIR-V translator); libclc
# is built from LLVM's source, the same tree, which goes in once.  Their own
# sources only: their dependencies are the runtime's, which freedesktop-sdk
# publishes.
image=$(sed -n 's/^image=//p' "$V/guest/flatpak/branches.conf" | head -n 1)
branch=$(sed -n 's/^\[\([0-9.]*\)\]$/\1/p' "$V/guest/flatpak/branches.conf" | head -n 1)
commit=$(sed -n 's/^commit=//p' "$V/guest/flatpak/branches.conf" | head -n 1)
mkdir -p "$W/fsrc"
podman run --rm --privileged --security-opt label=disable \
	-v "$W/fcache/buildstream:/root/.cache/buildstream" -v "$W/fcache/fdsdk-$branch:/src" -v "$W/fsrc:/out" -w /src \
	"registry.gitlab.com/freedesktop-sdk/infrastructure/freedesktop-sdk-docker-images/$image" \
	bash -c 'set -e; for e in extensions/mesa/mesa-extra extensions/mesa/libdrm components/llvm components/spirv-llvm-translator; do
		bst --no-colors source checkout --deps none --directory "/out/$(basename "$e")" "$e.bst"; done'
cat > "$W/fsrc/SOURCES.txt" <<EOF
The sources of vitrine's Mesa for Flatpak apps (org.freedesktop.Platform.GL.default),
built from freedesktop-sdk's release/$branch at $commit
(https://gitlab.com/freedesktop-sdk/freedesktop-sdk) with vitrine's patches
(guest/flatpak/branches.conf in https://github.com/tomtomnet/vitrine):
  mesa-extra/  extensions/mesa/mesa-extra.bst: Mesa, the patches applied
  libdrm/      extensions/mesa/libdrm.bst
  llvm/        components/llvm.bst, which extensions/mesa/llvm.bst copies;
               extensions/mesa/libclc.bst builds from the same source
  spirv-llvm-translator/  components/spirv-llvm-translator.bst
EOF
XZ_OPT=-T0 tar -C "$W/fsrc" -cJf "$out/sources.tar.xz" .
size=$(stat -c %s "$out/sources.tar.xz")
[ "$size" -gt 50000000 ] || { echo "sources.tar.xz is only $size bytes: the checkout missed something" >&2; exit 1; }
echo "hash $hash" > "$out/meta"
ls -la "$out"
