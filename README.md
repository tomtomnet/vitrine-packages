# vitrine packages

Ready-made builds of [vitrine](https://github.com/tomtomnet/vitrine)'s patched
packages, so that guests and hosts don't have to compile them:

- **guest** (Fedora 44 and 45): Mesa with the Xe and AMD native contexts and
  every video codec, Intel's media driver with the Xe native context, KWin,
  KWayland, KPipeWire, Qt base, KSvg and Kirigami with the research's patch
  sets, the cross-domain proxy and vitrine's guest tools;
- **host** (Fedora 44 and 45): KWin, KSvg, Kirigami and Qt base with the
  research's host sets, built from Fedora's current version of each;
- **flatpak**: Flathub's GL extension of the Flatpak runtimes
  (`org.freedesktop.Platform.GL.default`, 25.08 and 26.08) as
  freedesktop-sdk builds it, with vitrine's Mesa patches.

Each is built by vitrine's own build scripts, the ones its Builds window
runs, from a vitrine commit; a package is built again when its inputs in
vitrine change, and a host package also when Fedora updates it, once the
research's version table has a set made for Fedora's new version (a version
without one is listed in the run's summary as waiting for a port, and the
last build stays). A guest package vitrine no longer has leaves the
repository at the next run.

## Adding the repositories

In a guest:

    sudo dnf config-manager addrepo --from-repofile=https://tomtomnet.github.io/vitrine-packages/vitrine-guest.repo

On a host:

    sudo dnf config-manager addrepo --from-repofile=https://tomtomnet.github.io/vitrine-packages/vitrine-host.repo

The Mesa for Flatpak apps takes the place of Flathub's GL extension: a
system has one `org.freedesktop.Platform.GL.default` per runtime branch, from
one remote. Adding the remote changes nothing by itself; Flathub's goes, then
vitrine's comes in (for each branch the guest's runtimes use, 25.08 and/or
26.08, and its `-extra`; flatpak takes no commit over a newer one of another
remote, so `--reinstall` is not enough):

    sudo flatpak remote-add --if-not-exists vitrine-gl https://tomtomnet.github.io/vitrine-packages/vitrine-gl.flatpakrepo
    sudo flatpak uninstall -y org.freedesktop.Platform.GL.default//25.08 org.freedesktop.Platform.GL.default//25.08-extra
    sudo flatpak install -y vitrine-gl org.freedesktop.Platform.GL.default//25.08 org.freedesktop.Platform.GL.default//25.08-extra

`flatpak update` then takes vitrine's new builds from vitrine-gl. A runtime
installed later brings Flathub's again, and the same two commands put
vitrine's in its place; the other way (uninstall, then
`flatpak install flathub ...`) brings Flathub's back. vitrine's guest tools do
all of this by themselves, after each flatpak transaction and at boot, with a
remote of the same name.

vitrine's guest tools install the guest's packages from their medium and
keep them at those versions; the repositories are another way to get the
same builds.

Packages, repository metadata and the Flatpak repository are signed with the
key at `https://tomtomnet.github.io/vitrine-packages/RPM-GPG-KEY-vitrine` (fingerprint `DA12D166D89392E5C55A2C604330BA162885CD83`); dnf asks to
import it the first time.

## How it works

`.github/workflows/build.yml` runs every six hours and on demand:

1. `ci/plan.py` compares vitrine's packages with what is published
   (`https://tomtomnet.github.io/vitrine-packages/state/`).
2. A job per package that changed builds it on a GitHub runner
   (`ci/guest.sh`, `ci/host.sh`, `ci/flatpak.sh`). A guest package's release
   gets `.vpN`, its build number here, so that a new build is an update.
3. `ci/publish.py` signs the builds, puts them in this repository's
   releases (`guest-fc45`, `host-fc45`... hold each package's current and
   previous build), makes the repositories' metadata, which points at those
   files, and the site, which GitHub Pages serves.

## Sources

The `sources` release has the source RPM of each build (for host packages,
Fedora's source RPM and the patch set's folder) and the sources of the
Flatpak Mesa. The patches themselves are in vitrine's repository.

## Made by AI

The scripts in this repository are written by AI (Anthropic's Claude, through
Claude Code) under a human's direction.

## License

The scripts: GPL-2.0-or-later (see LICENSE). Each package keeps its own
license.
