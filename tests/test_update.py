"""Tests for src/update.py. Nothing is downloaded: GitHub is replaced."""
import contextlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import update  # noqa: E402


def release_zip(version):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("azan-pi/src/VERSION", version + "\n")
        z.writestr("azan-pi/install.sh", "")
    return data.getvalue()


class UpdateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        (self.dir / "SYSTEM").write_text("pi\n")
        self.patch(update, "HERE", self.dir)
        self.patch(update.os, "geteuid", lambda: 1000)
        self.latest, self.download = "1.10.0", release_zip("1.10.0")
        self.patch(update, "urlopen", self.github)
        self.run_installer = self.patch(update.subprocess, "run", mock.Mock())
        self.run_installer.return_value.returncode = 0

    def patch(self, target, name, value):
        p = mock.patch.object(target, name, value)
        p.start()
        self.addCleanup(p.stop)
        return value

    def github(self, url, timeout):
        if url.endswith("/latest"):
            reply = io.BytesIO()
            reply.url = f"{update.RELEASES}/tag/v{self.latest}"
            return reply
        self.assertEqual(url, f"{update.RELEASES}/download/v{self.latest}/azan-pi.zip")
        return io.BytesIO(self.download)

    def update(self, *args, installed="1.9.0", answer="y"):
        if installed:
            (self.dir / "VERSION").write_text(installed + "\n")
        with mock.patch("builtins.input", side_effect=[answer]), contextlib.redirect_stdout(io.StringIO()) as out:
            code = update.main(list(args))
        return code, out.getvalue()

    def test_version_order(self):
        self.assertGreater(update.numbers("1.10.0"), update.numbers("1.9.0"))
        self.assertGreater(update.numbers("0.0.1"), update.numbers("unknown"))

    def test_installs_a_newer_version(self):
        self.assertEqual(self.update()[0], 0)
        command = self.run_installer.call_args.args[0]
        self.assertEqual(command[0], "bash")
        self.assertTrue(command[1].endswith("/azan-pi/install.sh"))

    def test_installs_after_a_failed_install(self):
        self.update(installed=None)     # no VERSION file
        self.run_installer.assert_called_once()

    def test_installs_nothing_when_not_needed_or_wanted(self):
        for args, options in (((), {"installed": "1.10.0"}), ((), {"installed": "2.0.0"}),
                              ((), {"answer": "n"}), (("--check",), {})):
            with self.subTest(args=args, **options):
                self.assertEqual(self.update(*args, **options)[0], 0)
                self.run_installer.assert_not_called()

    def test_reports_a_failed_installer(self):
        self.run_installer.return_value.returncode = 1
        self.assertEqual(self.update()[0], 1)

    def test_bad_downloads_are_not_installed(self):
        for name, data, error in (("wrong version", release_zip("1.0.0"), RuntimeError),
                                  ("not a zip", b"<html>", zipfile.BadZipFile)):
            self.download = data
            with self.subTest(name), self.assertRaises(error):
                self.update()
            self.run_installer.assert_not_called()

    def test_refuses_to_run_as_root(self):
        self.patch(update.os, "geteuid", lambda: 0)
        with self.assertRaisesRegex(RuntimeError, "without sudo"):
            self.update()


if __name__ == "__main__":
    unittest.main()
