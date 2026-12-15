# vitrine packages

Ready-made builds of [vitrine](https://github.com/tomtomnet/vitrine)'s patched
packages, so that guests and hosts don't have to compile them:

- **guest** (Fedora 45): Mesa with the Xe and AMD native contexts and
  every video codec, Intel's media driver with the Xe native context, KWin,
  KWayland, KPipeWire, Qt base, KSvg and Kirigami with the research's patch
  sets, the cross-domain proxy and vitrine's guest tools;
- **host** (Fedora 45): KWin, KSvg, Kirigami and Qt base with the
  research's host sets, built from Fedora's current version of each;
- Fedora 44's repositories stay with their last builds (vitrine dropped
  Fedora 44 on 2026-12-15) and get no updates;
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

On a host, vitrine's Builds window takes these builds (its System part:
KWin, KSvg, Kirigami, Qt base). Where it would build one, it downloads the
build here instead when that is of the same patches and of the Fedora build
it would make one from (vitrine's `host/kde/published.sh`; the signatures
checked with this repository's key), else it builds it as before. Install…
then installs it as one of its own builds: version-locked, with KWin's
run-time switches (files in `$XDG_RUNTIME_DIR` that some of the patches
read) and commit timing, which VMs in the Desktop view pace their frames
with. Nothing to add to dnf.

The repository can also be used directly, for the packages alone, without
the switches and commit timing (vitrine's `host/kde/install.sh` says what
they are):

    sudo dnf config-manager addrepo --from-repofile=https://tomtomnet.github.io/vitrine-packages/vitrine-host.repo

then `sudo dnf upgrade`. A build here has a higher release than the Fedora
build it is made from, so dnf takes it in place of that one. dnf takes the
newest build from any repository, and Fedora's is sometimes the newer one:
after each Fedora update of these packages until a build here follows it, and
for as long as a new Plasma, Qt or KDE Frameworks version has no patch set yet
(the run summaries list those as waiting for a port). Those packages are then
Fedora's own, without the patches.

A priority over Fedora's repositories holds a host at the versions built
here instead, but only one whose installed Qt and KDE Frameworks are still
those versions. On a host that has Fedora's newer Qt or Frameworks already,
the distro-sync below downgrades much of KDE to the Fedora release's first
versions (tried 2026-12-15 on Fedora 45 with Qt 6.12.1, with Qt Base 6.11.2
here): check `dnf list --installed qt6-qtbase kf6-kcoreaddons` against
`dnf list --available --repo vitrine-host` first.

    sudo dnf config-manager setopt vitrine-host.priority=50
    sudo dnf distro-sync --skip-unavailable 'kwin*' 'qt6-qtbase*' 'kf6-ksvg*' 'kf6-kirigami*'

Builds the Builds window installed are version-locked (`dnf versionlock
list`): dnf leaves them as they are, the repository's builds too. Use one way
or the other: to go from the Builds window's to the repository's, use its
Revert… first (it removes the locks, the switches and commit timing).

With the priority, dnf takes these packages only from vitrine-host: Fedora's
newer versions wait until there is a build of them here, and so do Fedora's
updates of other packages that need those versions. Without it
(`sudo dnf config-manager unsetopt vitrine-host.priority`), dnf takes
Fedora's whenever they are newer.

Which build is installed: the repository column of

    dnf list --installed 'kwin*' 'qt6-qtbase*' 'kf6-ksvg*' 'kf6-kirigami*'

says `vitrine-host` for vitrine's, and their release has the patch set's
name (`rpm -q kwin`: `kwin-6.8.4-1.h684c_no82.fc45`).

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
keep them at those versions (dnf version locks), the tools' own package too
since 0.1.0-55: in a guest with the tools, a dnf upgrade takes none of this
repository's builds, and the tools are updated from vitrine. The guest
repository is for guests without them, where dnf takes Fedora's builds
whenever they are newer: Fedora's next Mesa, which has no native context,
until a build here follows it.

Packages, repository metadata and the Flatpak repository are signed with the
key at `https://tomtomnet.github.io/vitrine-packages/RPM-GPG-KEY-vitrine` (fingerprint `DA12D166D89392E5C55A2C604330BA162885CD83`); dnf asks to
import it the first time.

## How it works

`.github/workflows/build.yml` runs every two hours (GitHub may start a
scheduled run hours late, or skip it) and on demand:

1. `ci/plan.py` compares vitrine's packages with what is published
   (`https://tomtomnet.github.io/vitrine-packages/state/`).
2. A job per package that changed builds it on a GitHub runner
   (`ci/guest.sh`, `ci/host.sh`, `ci/flatpak.sh`). A guest package's release
   gets `.vpN`, its build number here, so that a new build is an update.
3. `ci/publish.py` signs the builds, puts them in this repository's
   releases (`guest-fc45`, `host-fc45`... hold each package's current and
   previous build), makes the repositories' metadata, which points at those
   files, and the site, which GitHub Pages serves.

vitrine's Builds window downloads a guest package, or the Mesa for Flatpak
apps, from here when the build here is of the same inputs as its build
there (`state/guest-fcN.txt`, `state/flatpak.txt`), its signatures checked
with the key vitrine ships; it builds the others itself.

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
