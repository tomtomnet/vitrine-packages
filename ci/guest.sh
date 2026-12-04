#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# guest.sh FEDORA "BUILD..." "PUBLISH..." "SERIALS" "HASHES": vitrine's guest
# packages (guest/build-rpms.sh, as vitrine's Builds window runs it) for
# Fedora FEDORA, into $WORK/out/PACKAGE/ for the packages to publish: their
# RPMs, their source RPM and meta ("hash HASH", "serial N").
#   SERIALS  "PACKAGE=N ...": each build's release gets ".vpN" after its dist
#            tag (kwin-6.8.3-1.2.g28v4m.fc45.vp3), so that a new build of the
#            same spec is an update for dnf
#   HASHES   "PACKAGE=HASH ...": build-rpms.sh's inputs of the spec as vitrine
#            has it (before the release changes here)
set -euo pipefail
rel=$1
read -r -a build <<< "$2"
read -r -a publish <<< "$3"
serials=$4 hashes=$5
V=$VITRINE W=$WORK
value() { tr ' ' '\n' <<< "$1" | sed -n "s/^$2=//p"; }

for p in "${build[@]}"; do
	n=$(value "$serials" "$p")
	spec=$(ls "$V/guest/$p"/*.spec)
	grep -q '^Release:.*%{?dist}' "$spec" || { echo "$spec: no Release line with %{?dist}" >&2; exit 1; }
	sed -i -E "0,/^(Release:.*)%\{\?dist\}/s//\1%{?dist}.vp$n/" "$spec"
	grep '^Release:' "$spec"
done

FEDORA_RELEASE=$rel RPMS_DIR=$W/rpms CACHE_DIR=$W/cache JOBS=$(nproc) MEMORY=${MEMORY:-12g} CCACHE=0 \
	bash "$V/guest/build-rpms.sh" --force "${build[@]}"

for p in "${publish[@]}"; do
	mkdir -p "$W/out/$p"
	find "$W/rpms/$p" -maxdepth 1 -name '*.rpm' ! -name '*.src.rpm' -exec cp {} "$W/out/$p/" \;
	# its source RPM: the spec as built, its patches and the files it
	# downloaded (in the build's cache)
	podman run --rm --security-opt label=disable -v "$V/guest:/src:ro" -v "$W/cache/sources:/sources:ro" \
		-v "$W/out/$p:/out" "registry.fedoraproject.org/fedora:$rel" bash -euc '
		p=$1
		dnf -y -q install rpm-build > /dev/null
		top=/tmp/top; mkdir -p $top/SOURCES
		spec=$(ls /src/$p/*.spec)
		find /src/$p -maxdepth 1 -type f ! -name "*.spec" -exec cp {} $top/SOURCES/ \;
		cp /sources/* $top/SOURCES/ 2> /dev/null || true
		if [ "$p" = tools ]; then
			v=$(rpmspec -q --srpm --qf "%{VERSION}" "$spec")
			tar -C /src --transform "s|^tools|vitrine-guest-tools-$v|" -czf $top/SOURCES/vitrine-guest-tools-$v.tar.gz tools
		fi
		rpmbuild -bs --nodeps --define "_topdir $top" "$spec"
		cp $top/SRPMS/*.src.rpm /out/' _ "$p"
	{
		echo "hash $(value "$hashes" "$p")"
		echo "serial $(value "$serials" "$p")"
	} > "$W/out/$p/meta"
	ls -la "$W/out/$p"
done
