#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-2.0-or-later
"""plan.py: what a run builds.

Compares vitrine's checkout ($VITRINE) with what the site ($SITE_URL) says is
published (state/*.json), and writes the jobs to $GITHUB_OUTPUT:
  guest    [{fedora, id, build, publish, serials, hashes}]: build-rpms.sh's
           packages whose inputs changed, each with the ones it is built
           against (built again, published only when changed)
  host     [{fedora, package, key, evr}]: the host's KDE packages whose
           recipe key or Fedora version changed
  flatpak  "true" when the Mesa for Flatpak apps' inputs changed
  builds   "true" when there is something to build (or a guest package to drop)
  site     "true" when the site was made by another ci/publish.py than this
           one (state/site.txt): made anew, nothing built
  any      "true" when there is something to publish: builds or site
$FORCE: "all", or words among guest:PACKAGE host:PACKAGE flatpak: build
those even when nothing changed.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

V = os.environ["VITRINE"]
SITE = os.environ["SITE_URL"].rstrip("/")
FORCE = os.environ.get("FORCE", "").split()
RELEASES = os.environ.get("FEDORA_RELEASES", "44 45").split()


def forced(word):
    return "all" in FORCE or word in FORCE


def state(name):
    """the published state/NAME.json, {} before the first publish"""
    try:
        with urllib.request.urlopen(f"{SITE}/state/{name}.json", timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise


def site_job():
    """the site to be made anew: its publish.py is not this one"""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "publish.py"), "rb") as f:
        mine = hashlib.sha256(f.read()).hexdigest()
    try:
        with urllib.request.urlopen(f"{SITE}/state/site.txt", timeout=60) as r:
            published = r.read().decode().split()
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        published = []
    return published[1:2] != [mine]


def run(*args, env=None):
    return subprocess.run(args, env={**os.environ, **(env or {})}, capture_output=True, text=True,
                          check=True).stdout


def sections(path):
    """{section: {name: value}} of an INI-like components.conf"""
    out, cur = {}, None
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.fullmatch(r"\[([^]]+)\]", line)
        if m:
            cur = out.setdefault(m.group(1), {})
        elif cur is not None and "=" in line:
            k, v = line.split("=", 1)
            cur[k.strip()] = v.strip()
    return out


def guest_jobs():
    """The build jobs, vitrine's guest packages of each release, and the published
    ones vitrine no longer has (publish.py drops them)"""
    conf = sections(f"{V}/guest/components.conf")
    jobs, current, gone = [], {}, []
    for rel in RELEASES:
        inputs = dict(l.split() for l in run("bash", f"{V}/guest/build-rpms.sh", "--print-inputs",
                                             env={"FEDORA_RELEASE": rel}).splitlines() if l.strip())
        pub = state(f"guest-fc{rel}").get("packages", {})
        current[rel] = list(inputs)
        gone += [f"{p} (Fedora {rel})" for p in pub if p not in inputs]
        changed = [p for p in inputs if forced(f"guest:{p}") or pub.get(p, {}).get("hash") != inputs[p]]
        deps = {p: [d for d in conf.get(p, {}).get("deps", "").split() if d in inputs] for p in inputs}

        def closure(p):
            seen = []
            for d in deps[p]:
                for x in closure(d) + [d]:
                    if x not in seen:
                        seen.append(x)
            return seen

        # a job for each changed package with those it is built against; jobs
        # that share a package become one
        groups = []
        for p in changed:
            g = set(closure(p) + [p])
            for other in [o for o in groups if o & g]:
                g |= other
                groups.remove(other)
            groups.append(g)
        order = list(inputs)  # components.conf's order, as build-rpms.sh's
        for g in groups:
            build = [p for p in order if p in g]
            serials = {p: pub.get(p, {}).get("serial", 0) + (1 if p in changed else 0) for p in build}
            # a package built again but not published keeps its published release
            for p in build:
                if p not in changed and not pub.get(p):
                    sys.exit(f"{p} (Fedora {rel}) is built against but was never published")
            jobs.append({
                "fedora": rel,
                "id": "-".join(build),
                "build": " ".join(build),
                "publish": " ".join(p for p in build if p in changed),
                "serials": " ".join(f"{p}={serials[p]}" for p in build),
                "hashes": " ".join(f"{p}={inputs[p]}" for p in build if p in changed),
            })
    return jobs, current, gone


def exact_entry(package, version):
    """Whether the research's version table names this version itself: a set the
    research ported to it and tested.  A catch-all (host/kwin/6.8.*) builds nothing
    here: an older set that happens to apply to a new release is not published."""
    table = open(f"{V}/host/kde/research/setup/versions.sh", encoding="utf-8").read()
    pat = rf"(^|[\s|]){re.escape(f'host/{package}/{version}')}\s*[|)]"
    return re.search(pat, table, re.M) is not None


waiting = []


def host_jobs():
    conf = sections(f"{V}/host/kde/components.conf")
    packages = [s["package"] for s in conf.values() if s.get("package")]
    jobs = []
    for rel in RELEASES:
        # the newest version of each in Fedora's repositories (updates included),
        # as the recipe takes it
        q = run("podman", "run", "--rm", f"registry.fedoraproject.org/fedora:{rel}", "dnf", "-q",
                "repoquery", "--latest-limit=1", "--arch=x86_64,noarch", "--qf", "%{name} %{evr}\n", *packages)
        evrs = dict(l.split() for l in q.splitlines() if l.strip())
        pub = state(f"host-fc{rel}").get("packages", {})
        for p in packages:
            evr = evrs.get(p)
            if not evr:
                print(f"host {p}: not in Fedora {rel}", file=sys.stderr)
                continue
            version = evr.split(":")[-1].split("-")[0]
            r = subprocess.run(["bash", f"{V}/host/kde/build.sh", "--print-set", p, version], capture_output=True)
            if r.returncode != 0 or not exact_entry(p, version):
                print(f"host {p} {evr} (Fedora {rel}): no set ported to {version} yet, not built", file=sys.stderr)
                waiting.append(f"{p} {version} (Fedora {rel})")
                continue
            key = run("bash", f"{V}/host/kde/build.sh", "--print-key", p).strip()
            old = pub.get(p, {})
            if forced(f"host:{p}") or old.get("key") != key or old.get("evr") != evr:
                jobs.append({"fedora": rel, "package": p, "key": key, "evr": evr})
    return jobs


def flatpak_job():
    h = run("bash", f"{V}/guest/build-flatpak.sh", "--print-inputs").split()[1]
    return forced("flatpak") or state("flatpak").get("hash") != h, h


def main():
    (guest, current, gone), host = guest_jobs(), host_jobs()
    flatpak, fhash = flatpak_job()
    site = site_job()
    builds = bool(guest or host or flatpak or gone)
    if site:
        print("the site was made by another ci/publish.py: made anew")
    if gone:
        print("no longer in vitrine, to drop:", ", ".join(gone))
    out = {
        "guest": json.dumps(guest),
        "guest_packages": json.dumps(current, separators=(",", ":")),
        "host": json.dumps(host),
        "flatpak": "true" if flatpak else "false",
        "flatpak_hash": fhash,
        "builds": "true" if builds else "false",
        "site": "true" if site else "false",
        "any": "true" if builds or site else "false",
    }
    for k, v in out.items():
        print(f"{k}={v}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            if waiting:
                f.write("**Waiting for a port** (Fedora has these, vitrine has no set made for them yet; "
                        "the last published build stays):\n\n" + "".join(f"- {w}\n" for w in waiting) + "\n")
            if gone:
                f.write("**Dropped** (no longer in vitrine): " + ", ".join(gone) + "\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            for k, v in out.items():
                f.write(f"{k}={v}\n")


main()
