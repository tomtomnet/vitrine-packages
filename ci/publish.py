#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-2.0-or-later
"""publish.py: signs this run's builds, puts them in the releases and makes the
site ($SITE_DIR), which the workflow then deploys to GitHub Pages.

Run in Fedora (createrepo_c, rpm-sign, gnupg2, flatpak, ostree, gh).
  $ARTIFACTS       the run's artifacts, one folder each: guest-fcR-ID/PACKAGE/,
                   host-fcR-PACKAGE/PACKAGE/, flatpak/
  $SIGNING_KEY     the armored secret key packages and metadata are signed with
  $REPO            owner/name of this repository; $SITE_URL its Pages site
  $VITRINE_COMMIT  the vitrine commit built
  $GUEST_PACKAGES  vitrine's guest packages of each release, {"45": ["tools", ...]}
                   (plan.py): a published one not there any more is dropped
The releases (one each, files replaced as builds come):
  guest-fcR, host-fcR  the RPMs of each package's current and previous build
  sources              their source RPMs (host: Fedora's, and the patch set),
                       the Flatpak Mesa's sources
  flatpak              flatpak-repo.tar: the OSTree repository the site serves
The site: the dnf repositories' metadata (guest/fedora-R/x86_64/,
host/fedora-R/x86_64/; the packages are the releases' files), the Flatpak
repository (flatpak/), the .repo and .flatpakrepo files, the key, state/.
"""
import base64
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

A = os.environ["ARTIFACTS"]
S = os.environ["SITE_DIR"]
REPO = os.environ["REPO"]
SITE = os.environ["SITE_URL"].rstrip("/")
COMMIT = os.environ["VITRINE_COMMIT"]
RELEASES = os.environ.get("FEDORA_RELEASES", "45").split()
# releases no longer built (vitrine dropped Fedora 44 on 2026-12-15): their last
# builds stay served, so that dnf on a machine still on one finds its repository
FROZEN = [r for r in os.environ.get("FEDORA_FROZEN_RELEASES", "44").split() if r not in RELEASES]
DL = f"https://github.com/{REPO}/releases/download"
NOW = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
TMP = tempfile.mkdtemp()


def sh(*args, capture=False, check=True):
    print("+", " ".join(args), flush=True)
    r = subprocess.run(args, text=True, capture_output=capture, check=check)
    return r.stdout if capture else r.returncode


# --- the key ---------------------------------------------------------------------
os.environ["GNUPGHOME"] = os.path.join(TMP, "gnupg")
os.makedirs(os.environ["GNUPGHOME"], mode=0o700)
subprocess.run(["gpg", "--batch", "--import"], input=os.environ["SIGNING_KEY"], text=True, check=True,
               capture_output=True)
FPR = next(l.split(":")[9] for l in sh("gpg", "--list-secret-keys", "--with-colons", capture=True).splitlines()
           if l.startswith("fpr:"))
print("signing with", FPR)


# --- state -----------------------------------------------------------------------
def get_state(name):
    try:
        with urllib.request.urlopen(f"{SITE}/state/{name}.json", timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise


states = {}


def state(name):
    if name not in states:
        states[name] = get_state(name)
        states[name].setdefault("packages", {})
    return states[name]


# --- releases --------------------------------------------------------------------
TITLES = {
    "sources": "Sources of the published builds",
    "flatpak": "The Mesa for Flatpak apps (the OSTree repository the site serves)",
}


def ensure_release(tag):
    if sh("gh", "release", "view", tag, "-R", REPO, capture=False, check=False) == 0:
        return
    kind, _, fc = tag.partition("-")
    title = TITLES.get(tag) or f"{'Guest' if kind == 'guest' else 'Host'} packages for Fedora {fc[2:]}"
    sh("gh", "release", "create", tag, "-R", REPO, "--title", title, "--latest=false",
       "--notes", "Files of the package repositories: see the README. Replaced as new builds come.")


def assets(tag):
    out = sh("gh", "release", "view", tag, "-R", REPO, "--json", "assets", "--jq", ".assets[].name", capture=True)
    return set(out.split())


def github_name(path):
    """The file renamed as GitHub names a release asset (\"^\" and other characters
    become \".\"), so that the name kept in the state is the asset's"""
    d, n = os.path.split(path)
    safe = re.sub(r"[^A-Za-z0-9._-]", ".", n)
    if safe != n:
        os.rename(path, os.path.join(d, safe))
    return os.path.join(d, safe)


def upload(tag, files):
    if not files:
        return
    ensure_release(tag)
    sh("gh", "release", "upload", tag, "-R", REPO, "--clobber", *files)
    have = assets(tag)
    lost = [os.path.basename(f) for f in files if os.path.basename(f) not in have]
    if lost:
        sys.exit(f"{tag}: GitHub renamed {lost}: the repository metadata would not find them")


def delete(tag, names):
    have = assets(tag) if names else set()
    for n in names:
        if n in have:
            sh("gh", "release", "delete-asset", tag, n, "-R", REPO, "-y")


def sign_rpms(files):
    if files:
        sh("rpmsign", "--addsign", "--define", f"_gpg_name {FPR}", *files)


def meta(path):
    return dict(l.split(None, 1) for l in open(path, encoding="utf-8").read().splitlines() if l.strip())


# --- this run's packages ------------------------------------------------------------
changed_repos = set()


def publish_package(kind, rel, d):
    pkg = os.path.basename(d)
    m = meta(os.path.join(d, "meta"))
    rpms = sorted(github_name(f) for f in glob.glob(f"{d}/*.rpm") if not f.endswith(".src.rpm"))
    srcs = sorted(github_name(f) for f in glob.glob(f"{d}/*.src.rpm")) + sorted(glob.glob(f"{d}/*-patches.tar.gz"))
    tag = f"{kind}-fc{rel}"
    st = state(tag)["packages"]
    old = st.get(pkg, {})
    names = [os.path.basename(f) for f in rpms]
    if names == old.get("files"):
        # the same build again (a host package's version-release; a guest
        # package's .vpN: a publish-only rerun): the one published stays, and
        # its previous one with it
        print(f"{tag} {pkg}: {names[0]} is published already")
        old.update({k: (int(v) if k == "serial" else v) for k, v in m.items()}, vitrine=COMMIT)
        return
    # a host package's source RPM is Fedora's, signed by Fedora: it keeps that signature
    sign_rpms(rpms + ([f for f in srcs if f.endswith(".rpm")] if kind == "guest" else []))
    upload(tag, rpms)
    upload("sources", srcs)
    keep = set(names)
    delete(tag, [n for n in old.get("previous", []) if n not in keep])
    delete("sources", [n for n in old.get("previous_sources", []) if n not in {os.path.basename(f) for f in srcs}])
    new = {"files": names, "sources": [os.path.basename(f) for f in srcs],
           "previous": old.get("files", []), "previous_sources": old.get("sources", []),
           "vitrine": COMMIT, "published": NOW}
    new.update({k: (int(v) if k == "serial" else v) for k, v in m.items()})
    st[pkg] = new
    changed_repos.add(tag)


for art in sorted(glob.glob(f"{A}/guest-fc*")):
    rel = os.path.basename(art).split("-")[1][2:]
    for d in sorted(glob.glob(f"{art}/*/")):
        publish_package("guest", rel, d.rstrip("/"))
for art in sorted(glob.glob(f"{A}/host-fc*")):
    rel = os.path.basename(art).split("-")[1][2:]
    for d in sorted(glob.glob(f"{art}/*/")):
        publish_package("host", rel, d.rstrip("/"))

# guest packages vitrine no longer has (Mutter since vitrine 54e413b): their files
# go, and the metadata made below no longer lists them.  Host packages stay: a
# host package vitrine has no set for in Fedora's next version keeps its last build.
current = json.loads(os.environ.get("GUEST_PACKAGES") or "{}")
for rel in RELEASES:
    if not current.get(rel):
        continue  # no list (an older plan): nothing is dropped
    tag = f"guest-fc{rel}"
    st = state(tag)["packages"]
    for pkg in [p for p in st if p not in current[rel]]:
        old = st.pop(pkg)
        print(f"{tag} {pkg}: no longer in vitrine, dropped")
        delete(tag, old.get("files", []) + old.get("previous", []))
        delete("sources", old.get("sources", []) + old.get("previous_sources", []))
        changed_repos.add(tag)


# --- the dnf repositories' metadata (all of them: the site is made anew) -----------
# of the files the state names only: a file of a run that failed before its state
# was published is no package of the repository, and goes
os.makedirs(S, exist_ok=True)
repos = []
for kind in ("guest", "host"):
    for rel in RELEASES + FROZEN:
        tag = f"{kind}-fc{rel}"
        if sh("gh", "release", "view", tag, "-R", REPO, check=False) != 0:
            continue
        want = {n for p in state(tag)["packages"].values() for n in p.get("files", []) + p.get("previous", [])}
        stray = sorted(n for n in assets(tag) if n not in want)
        if stray:
            print(f"{tag}: {len(stray)} files no state names: deleted")
            delete(tag, stray)
        if not want:
            continue
        work = os.path.join(TMP, tag)
        os.makedirs(work)
        sh("gh", "release", "download", tag, "-R", REPO, "-p", "*.rpm", "-D", work)
        sh("createrepo_c", "--baseurl", f"{DL}/{tag}/", "--general-compress-type", "zstd", work)
        dest = os.path.join(S, kind, f"fedora-{rel}", "x86_64")
        os.makedirs(dest)
        shutil.copytree(os.path.join(work, "repodata"), os.path.join(dest, "repodata"))
        sh("gpg", "--batch", "--yes", "--armor", "--detach-sign", "--local-user", FPR,
           os.path.join(dest, "repodata", "repomd.xml"))
        shutil.rmtree(work)
        repos.append((kind, rel))


# --- the Flatpak repository ---------------------------------------------------------------
flat = os.path.join(S, "flatpak")
fstate = state("flatpak")
if sh("gh", "release", "view", "flatpak", "-R", REPO, check=False) == 0 and "flatpak-repo.tar" in assets("flatpak"):
    sh("gh", "release", "download", "flatpak", "-R", REPO, "-p", "flatpak-repo.tar", "-D", TMP)
    sh("tar", "-C", S, "-xf", os.path.join(TMP, "flatpak-repo.tar"))
# the artifact's files, or (artifacts of 2026-12-04) its folder flatpak/
new_flatpak = glob.glob(f"{A}/flatpak/meta") or glob.glob(f"{A}/flatpak/flatpak/meta")
if new_flatpak:
    d = os.path.dirname(new_flatpak[0])
    m = meta(new_flatpak[0])
    sources = os.path.join(d, "sources.tar.xz")
    if not os.path.exists(sources) or os.path.getsize(sources) < 1000000:
        sys.exit("the Flatpak Mesa's sources.tar.xz is missing or (nearly) empty: not published without its sources")
    built = os.path.join(TMP, "flatpak-built")
    os.makedirs(built)
    sh("tar", "-C", built, "-xf", os.path.join(d, "flatpak.tar"))
    if not os.path.isdir(flat):
        sh("ostree", "init", "--mode=archive-z2", f"--repo={flat}")
    refs = sh("ostree", "refs", f"--repo={built}/repo", capture=True).split()
    sh("ostree", "pull-local", f"--repo={flat}", f"{built}/repo", *refs)
    for ref in refs:
        rev = sh("ostree", "rev-parse", f"--repo={flat}", ref, capture=True).strip()
        sh("ostree", "gpg-sign", f"--repo={flat}", f"--gpg-homedir={os.environ['GNUPGHOME']}", rev, FPR)
    sh("flatpak", "build-update-repo", "--prune", f"--gpg-sign={FPR}",
       f"--gpg-homedir={os.environ['GNUPGHOME']}", "--title=vitrine's Mesa for Flatpak apps", flat)
    tarball = os.path.join(TMP, "flatpak-repo.tar")
    sh("tar", "-C", S, "-cf", tarball, "flatpak")
    upload("flatpak", [tarball])
    srcname = f"flatpak-mesa-{m['hash'][:12]}-sources.tar.xz"
    src = os.path.join(TMP, srcname)
    if os.path.exists(os.path.join(d, "sources.tar.xz")):
        shutil.copy(os.path.join(d, "sources.tar.xz"), src)
        upload("sources", [src])
        delete("sources", [n for n in fstate.get("previous_sources", []) if n != srcname])
    fstate.update(hash=m["hash"], vitrine=COMMIT, published=NOW,
                  branches=open(os.path.join(built, "branches"), encoding="utf-8").read().split("\n"),
                  previous_sources=fstate.get("sources", []), sources=[srcname])


# --- the site ------------------------------------------------------------------
owner, name = REPO.split("/")
pub = sh("gpg", "--armor", "--export", FPR, capture=True)
with open(os.path.join(S, "RPM-GPG-KEY-vitrine"), "w", encoding="utf-8") as f:
    f.write(pub)
for kind, what in (("guest", "vitrine's guest packages"), ("host", "vitrine's host packages")):
    with open(os.path.join(S, f"vitrine-{kind}.repo"), "w", encoding="utf-8") as f:
        f.write(f"[vitrine-{kind}]\n"
                f"name={what} for Fedora $releasever\n"
                f"baseurl={SITE}/{kind}/fedora-$releasever/$basearch/\n"
                "enabled=1\n"
                "gpgcheck=1\n"
                "repo_gpgcheck=0\n"
                f"gpgkey={SITE}/RPM-GPG-KEY-vitrine\n"
                "metadata_expire=6h\n")
if os.path.isdir(flat):
    key = base64.b64encode(subprocess.run(["gpg", "--export", FPR], capture_output=True, check=True).stdout)
    with open(os.path.join(S, "vitrine-gl.flatpakrepo"), "w", encoding="utf-8") as f:
        f.write("[Flatpak Repo]\n"
                "Title=vitrine's Mesa for Flatpak apps\n"
                f"Url={SITE}/flatpak/\n"
                f"Homepage=https://github.com/{owner}/vitrine\n"
                "Comment=Flathub's GL extension of the Flatpak runtimes with vitrine's Mesa patches\n"
                f"GPGKey={key.decode()}\n")
os.makedirs(os.path.join(S, "state"), exist_ok=True)
for n in ("guest-fc" + r for r in RELEASES + FROZEN):
    state(n)
for n in ("host-fc" + r for r in RELEASES + FROZEN):
    state(n)
for n, st in states.items():
    if n == "flatpak" and not st.get("hash"):
        continue
    with open(os.path.join(S, "state", f"{n}.json"), "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1, sort_keys=True)
    # the same for vitrine's guest/published.sh and host/kde/published.sh,
    # which read it without a JSON parser: "base URL", then "PACKAGE HASH
    # FILE..." (guest) or "PACKAGE KEY EVR AGAINST FILE..." (host: Fedora's EVR
    # it is built from, AGAINST "NAME=EVR,..." or -), or "hash HASH" and
    # "branch BRANCH MESA COMMIT" (the Flatpak Mesa)
    if n.startswith("guest-"):
        lines = [f"base {DL}/{n}/"] + [" ".join([k, v.get("hash", "-"), *v.get("files", [])])
                                      for k, v in sorted(st["packages"].items())]
    elif n.startswith("host-"):
        lines = [f"base {DL}/{n}/"] + [" ".join([k, v.get("key", "-"), v.get("evr", "-"), v.get("against") or "-",
                                                 *v.get("files", [])])
                                      for k, v in sorted(st["packages"].items())]
    elif n == "flatpak":
        lines = [f"base {SITE}/flatpak", f"hash {st['hash']}"] + [f"branch {b}" for b in st.get("branches", []) if b.strip()]
    else:
        continue
    with open(os.path.join(S, "state", f"{n}.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
# which publish.py made the site: ci/plan.py has it made anew by another
with open(os.path.abspath(__file__), "rb") as f:
    mine = hashlib.sha256(f.read()).hexdigest()
with open(os.path.join(S, "state", "site.txt"), "w", encoding="utf-8") as f:
    f.write(f"publish {mine}\n")
rows = "\n".join(f"<li>{k}: Fedora {r}{' (no longer updated)' if r in FROZEN else ''}</li>" for k, r in repos)
with open(os.path.join(S, "index.html"), "w", encoding="utf-8") as f:
    f.write(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>vitrine packages</title></head>
<body>
<h1>vitrine packages</h1>
<p>Builds of <a href="https://github.com/{owner}/vitrine">vitrine</a>'s patched packages.
See the <a href="https://github.com/{REPO}">README</a>.</p>
<pre>
sudo dnf config-manager addrepo --from-repofile={SITE}/vitrine-guest.repo   # in a guest
# on a host, vitrine's Builds window downloads and installs these builds; or, the packages alone (see the README):
sudo dnf config-manager addrepo --from-repofile={SITE}/vitrine-host.repo
sudo flatpak remote-add --if-not-exists vitrine-gl {SITE}/vitrine-gl.flatpakrepo   # then, per runtime branch:
sudo flatpak uninstall -y org.freedesktop.Platform.GL.default//25.08 org.freedesktop.Platform.GL.default//25.08-extra
sudo flatpak install -y vitrine-gl org.freedesktop.Platform.GL.default//25.08 org.freedesktop.Platform.GL.default//25.08-extra
</pre>
<p>Repositories:</p><ul>
{rows}
</ul>
<p>Signing key: {FPR}</p>
</body></html>
""")
print("site ready:", S)
