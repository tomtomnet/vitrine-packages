#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# host.sh FEDORA PACKAGE KEY EVR: one of the host's KDE packages
# (host/kde/build.sh, as vitrine's Builds window runs it) for Fedora FEDORA's
# Plasma, into $WORK/out/PACKAGE/: the RPMs, Fedora's source RPM it is built
# from, the patch set's folder (PACKAGE-EVR-patches.tar.gz) and meta.
set -euo pipefail
rel=$1 pkg=$2 key=$3 evr=$4
V=$VITRINE W=$WORK
printf 'NAME="Fedora Linux"\nID=fedora\nVERSION_ID=%s\n' "$rel" > "$W/os-release"
OS_RELEASE=$W/os-release MEMORY=${MEMORY:-12g} \
	bash "$V/host/kde/build.sh" --package "$pkg" --plasma fedora --out "$W/hostout" --work "$W/hostwork" -j "$(nproc)"

out=$W/out/$pkg
mkdir -p "$out"
find "$W/hostout" -path '*/.new' -prune -o -name '*.rpm' ! -name '*.src.rpm' -print -exec cp {} "$out/" \;
srpm=$(find "$W/hostwork" -name "$pkg-[0-9]*.src.rpm" | sort -V | tail -n 1)
[ -n "$srpm" ] || { echo "no source RPM of $pkg in $W/hostwork" >&2; exit 1; }
cp "$srpm" "$out/"
# the patches: the folder of the research's sets the recipe reads for it
dir=$(sed -n "/^package=$pkg\$/,/^\[/s|^patches=||p" "$V/host/kde/components.conf" | head -n 1)
[ -n "$dir" ] || { echo "no patches= for $pkg in host/kde/components.conf" >&2; exit 1; }
main=$(find "$out" -name "$pkg-[0-9]*.rpm" ! -name '*.src.rpm' | head -n 1)
[ -n "$main" ] || { echo "no $pkg package built" >&2; exit 1; }
version=$(basename "$main" | sed -E "s/^$pkg-//; s/\.(x86_64|noarch|i686)\.rpm\$//")
tar -C "$V/host/kde/$(dirname "$dir")" -czf "$out/$pkg-$version-patches.tar.gz" "$(basename "$dir")"
{
	echo "key $key"
	echo "evr $evr"
} > "$out/meta"
ls -la "$out"
