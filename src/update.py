"""Updates azan to the latest release on GitHub. Run it with:  azan update

Uses only Python's standard library and the system's Python, so it still works
when the speaker library or the venv is broken.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
RELEASES = "https://github.com/nourfanous/azan-cast/releases"


def read(name):
    try:
        return (HERE / name).read_text().strip()
    except OSError:
        return ""


def numbers(version):
    """"1.10.0" -> (1, 10, 0), so that 1.10.0 counts as newer than 1.9.0."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return (0, 0, 0)    # unknown, so any release is newer
    return tuple(int(n) for n in version.split("."))


def latest_version():
    # GitHub sends .../releases/latest on to .../releases/tag/v1.2.3
    with urlopen(f"{RELEASES}/latest", timeout=30) as r:
        found = re.search(r"/releases/tag/v(\d+\.\d+\.\d+)$", r.url)
    if not found:
        raise RuntimeError(f"Could not find a release at {RELEASES}")
    return found[1]


def download(system, version, folder):
    """Downloads and unpacks a release. Returns the folder with its installer."""
    name = f"azan-{system}"
    file = Path(folder) / f"{name}.zip"
    with urlopen(f"{RELEASES}/download/v{version}/{name}.zip", timeout=60) as r, file.open("wb") as f:
        shutil.copyfileobj(r, f)
    with zipfile.ZipFile(file) as z:
        z.extractall(folder)    # also checks every file against its checksum
    release = Path(folder) / name
    if (release / "src/VERSION").read_text().strip() != version:
        raise RuntimeError("The download has the wrong version number.")
    return release


def main(args):
    if args not in ([], ["--check"]):
        print("Use:  azan update            install the latest version\n"
              "      azan update --check    only see if there is a newer version")
        return 2
    if os.geteuid() == 0:
        raise RuntimeError("Please run this as your normal user, without sudo.")
    system = read("SYSTEM")
    if system not in ("pi", "ubuntu"):
        raise RuntimeError(f"Can't tell which download this computer needs. Please install it by hand from {RELEASES}")

    installed = read("VERSION")
    latest = latest_version()
    if numbers(installed) >= numbers(latest):
        print(f"Already up to date ({installed}).")
        return 0
    print(f"New version available: {installed or 'unknown'} -> {latest}")
    print(f"What's new: {RELEASES}/tag/v{latest}")
    if args:
        print("To install it, run: ./azan update")
        return 0
    try:
        answer = input("Install it now? Your settings are kept. [Y/n] ").strip().lower()
    except EOFError:
        answer = "n"
    if answer not in ("", "y", "yes"):
        print("Nothing was changed.")
        return 0

    with tempfile.TemporaryDirectory(prefix="azan-update-") as folder:
        print("Downloading...", flush=True)
        release = download(system, latest, folder)
        if subprocess.run(["bash", str(release / "install.sh")]).returncode:
            print("\nThe update did not finish. To try again, run: ./azan update")
            return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit("\nStopped. If the install had started, run ./azan update again.")
    except HTTPError as err:
        sys.exit(f"GitHub did not have the release ({err}). Look at {RELEASES}")
    except (OSError, RuntimeError, zipfile.BadZipFile) as err:
        sys.exit(f"Update failed: {err}")
