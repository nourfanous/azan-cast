"""Builds the real downloads and runs their installers in a temporary home folder.

Stand-ins for sudo, systemctl and the venv come first in PATH, so nothing on this
computer changes and nothing is downloaded.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEMS = ("pi", "ubuntu")

STAND_INS = {
    # Writes unit files to a temporary folder and only notes everything else.
    "sudo": """
echo "$*" >> "$TEST_DIR/sudo.log"
case "$1" in
  tee) cat > "$TEST_DIR/units/$(basename "$2")" ;;
  ufw) [ "$2" != status ] || echo "Status: inactive" ;;
esac""",
    "systemctl": '[ "$1" != is-active ] || exit "${SERVICE_EXIT:-0}"',
    "sleep": "",
    # "python3 -m venv DIR" makes a venv with a pip that installs nothing.
    "python3": """
[ "$1 $2" = "-m venv" ] || exec "$REAL_PYTHON" "$@"
mkdir -p "$3/bin"
printf '#!/bin/bash\\nexit "${PIP_EXIT:-0}"\\n' > "$3/bin/pip"
printf '#!/bin/bash\\nPYTHONPATH="$FAKES" exec "$REAL_PYTHON" "$@"\\n' > "$3/bin/python"
chmod +x "$3/bin/pip" "$3/bin/python"
""",
}


def tracked_files(folder=""):
    out = subprocess.run(["git", "ls-files", "-z", "--", folder or "."], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout
    return [f for f in out.split("\0") if f]


class InstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.build = Path(folder.name)
        # Build in a copy, because the build script deletes dist/.
        for name in tracked_files():
            (cls.build / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, cls.build / name)
        for command in (["git", "init", "-q"], ["git", "add", "-A"], ["bash", "scripts/build-release.sh"]):
            subprocess.run(command, cwd=cls.build, check=True, capture_output=True)
        for system in SYSTEMS:
            with zipfile.ZipFile(cls.build / f"dist/azan-{system}.zip") as z:
                z.extractall(cls.build / "unpacked")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.azan = self.tmp / "home/azan"
        for name in ("home", "bin", "units"):
            (self.tmp / name).mkdir()
        for name, script in STAND_INS.items():
            file = self.tmp / "bin" / name
            file.write_text("#!/bin/bash\n" + script + "\n")
            file.chmod(0o755)

    def install(self, system="pi", ok=True, **env):
        r = subprocess.run(
            ["bash", str(self.build / f"unpacked/azan-{system}/install.sh")],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
            env={**os.environ, "HOME": str(self.tmp / "home"), "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
                 "TEST_DIR": str(self.tmp), "REAL_PYTHON": sys.executable, "FAKES": str(ROOT / "tests/fakes"), **env})
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout

    def read(self, name):
        return (self.azan / name).read_text(encoding="utf-8")

    def test_downloads_are_complete(self):
        for system in SYSTEMS:
            with zipfile.ZipFile(self.build / f"dist/azan-{system}.zip") as z:
                files = {n.removeprefix(f"azan-{system}/") for n in z.namelist() if not n.endswith("/")}
            self.assertEqual(files, {"install.sh", "README.md", *tracked_files("src")})

    def test_new_install(self):
        for system, services in (("pi", ["azan.service"]),
                                 ("ubuntu", ["azan.service", "azan-keep-awake.service"])):
            with self.subTest(system):
                self.setUp()
                self.install(system)
                for name in tracked_files("src"):
                    if name != "src/install-common.sh":
                        self.assertTrue((self.azan / Path(name).name).is_file(), f"{name} was not installed")
                self.assertEqual(self.read("SYSTEM").strip(), system)
                self.assertEqual(self.read("VERSION"), (ROOT / "src/VERSION").read_text())
                self.assertEqual({p.name for p in (self.tmp / "units").iterdir()}, set(services))
                self.assertIn(f"ExecStart={self.azan}/venv/bin/python {self.azan}/azan.py run",
                              (self.tmp / "units/azan.service").read_text())
                self.assertIn(f"systemctl restart {' '.join(services)}\n", (self.tmp / "sudo.log").read_text())

    def test_update_keeps_the_users_settings_and_lists_new_ones(self):
        self.install()
        mine = "[speaker]\nname = Kitchen\n"
        (self.azan / "settings.ini").write_text(mine)
        out = self.install()
        self.assertEqual(self.read("settings.ini"), mine)
        self.assertIn("[advanced] port = 8765", out)
        self.assertNotIn("[speaker] name", out)

    def test_update_keeps_the_users_own_files(self):
        self.install()
        (self.azan / "Athan.mp3").write_text("my recording")
        self.install()
        self.assertEqual(self.read("Athan.mp3"), "my recording")
        self.assertEqual((self.azan / "Athan.mp3.new").read_bytes(), (ROOT / "src/Athan.mp3").read_bytes())
        self.assertFalse((self.azan / "Fajar.mp3.new").exists())

    def test_update_replaces_files_from_an_older_version(self):
        self.install()
        old = self.azan / "Athan.mp3"
        old.write_text("older recording")
        checksum = subprocess.run(["sha256sum", "Athan.mp3"], cwd=self.azan, check=True,
                                  capture_output=True, text=True).stdout
        (self.azan / ".shipped").write_text(checksum)
        self.install()
        self.assertEqual(old.read_bytes(), (ROOT / "src/Athan.mp3").read_bytes())
        self.assertFalse((self.azan / "Athan.mp3.new").exists())

    def test_failed_install_can_be_run_again(self):
        self.assertIn("INSTALL FAILED", self.install(ok=False, PIP_EXIT="1"))
        self.assertFalse((self.azan / "VERSION").exists())
        self.assertIn("INSTALL FAILED", self.install(ok=False, SERVICE_EXIT="3"))
        self.assertFalse((self.azan / "VERSION").exists())
        self.install()
        self.assertTrue((self.azan / "VERSION").exists())


class RepoTest(unittest.TestCase):
    def test_shell_scripts_have_no_syntax_errors(self):
        for name in tracked_files():
            if name.endswith(".sh") or name == "src/azan":
                with self.subTest(name):
                    r = subprocess.run(["bash", "-n", name], cwd=ROOT, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stderr)

    def test_changelog_has_this_version(self):
        version = (ROOT / "src/VERSION").read_text().strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertIn(f"## {version}", (ROOT / "CHANGELOG.md").read_text().splitlines())


if __name__ == "__main__":
    unittest.main()
