"""Tests for src/azan.py, with a pretend speaker and a pretend clock."""
import csv
import logging
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path[:0] = [str(ROOT / "tests/fakes"), str(SRC)]
import azan  # noqa: E402


class Stop(Exception):
    """Ends the service's endless loop."""


class Clock:
    """Replaces the time module: sleeping moves the clock instead of waiting."""

    def __init__(self, start, stop_after=timedelta(days=2)):
        self.now = start.timestamp()
        self.end = self.now + stop_after.total_seconds()

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += max(seconds, 0.001)
        if self.now > self.end:
            raise Stop


class AzanTest(unittest.TestCase):
    """Runs each test in a temporary install folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        shutil.copy(SRC / "alrashid_prayer_times.csv", self.dir)
        for name in ("Athan.mp3", "Fajar.mp3"):
            (self.dir / name).write_bytes(b"0123456789")
        self.patch("HERE", self.dir)
        self.patch("STATE_FILE", self.dir / "state.json")
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def patch(self, name, value):
        p = mock.patch.object(azan, name, value)
        p.start()
        self.addCleanup(p.stop)
        return value

    def settings(self, text=""):
        (self.dir / "settings.ini").write_text(text, encoding="utf-8")
        return azan.Settings()

    def set_clock(self, *when, **kwargs):
        clock = self.patch("time", Clock(datetime(*when, tzinfo=self.settings().tz), **kwargs))

        class FakeDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.fromtimestamp(clock.now, tz)

        self.patch("datetime", FakeDatetime)
        return clock


class TimetableTest(unittest.TestCase):
    def test_every_day_is_there_once_with_times_in_order(self):
        with open(SRC / "alrashid_prayer_times.csv", newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        leap_year = [date(2028, 1, 1) + timedelta(days=n) for n in range(366)]
        self.assertEqual([(int(r["month"]), int(r["day"])) for r in rows],
                         [(d.month, d.day) for d in leap_year])
        for row in rows:
            times = [datetime.strptime(row[p], "%H:%M") for p in azan.PRAYERS]
            self.assertEqual(times, sorted(set(times)), f"{row['month']}/{row['day']}")


class SettingsTest(AzanTest):
    def test_fallbacks_match_the_shipped_settings(self):
        shipped = vars(self.settings((SRC / "settings.ini").read_text(encoding="utf-8")))
        self.assertEqual(vars(self.settings("")), shipped)

    def test_user_values_are_used(self):
        cfg = self.settings("[speaker]\nname = Whole house\n[volume]\nfajr = 3\nasr = 99\nisha = -1\n"
                            "[play]\ndhuhr = no\n[advanced]\nutc_offset_hours = 5.5\nport = 9000\n")
        self.assertEqual(cfg.speaker, "Whole house")
        self.assertEqual([cfg.volume[p] for p in ("fajr", "asr", "isha", "dhuhr")], [0.3, 1, 0, 0.5])
        self.assertEqual([p for p in azan.PRAYERS if not cfg.enabled[p]], ["dhuhr"])
        self.assertEqual(cfg.tz.utcoffset(None), timedelta(hours=5.5))
        self.assertEqual(cfg.port, 9000)

    def test_missing_recording_is_reported(self):
        with self.assertRaisesRegex(SystemExit, "nope.mp3"):
            self.settings("[audio]\nfajr = nope.mp3\n")


class StateTest(AzanTest):
    def test_save_keeps_other_values_and_none_removes(self):
        azan.save_state(speaker={"name": "Kitchen"}, last_played="x")
        azan.save_state(speaker=None)
        self.assertEqual(azan.load_state(), {"last_played": "x"})

    def test_damaged_state_file_is_ignored(self):
        azan.STATE_FILE.write_text("{broken")
        self.assertEqual(azan.load_state(), {})


class ScheduleTest(AzanTest):
    def next(self, cfg, *when):
        prayer, at = azan.upcoming(datetime(*when, tzinfo=cfg.tz), cfg)
        return prayer, at.date()

    def test_next_prayer(self):
        cfg = self.settings()
        self.assertEqual(self.next(cfg, 2027, 1, 1, 0, 0), ("fajr", date(2027, 1, 1)))
        self.assertEqual(self.next(cfg, 2027, 1, 1, 12, 0), ("dhuhr", date(2027, 1, 1)))
        self.assertEqual(self.next(cfg, 2027, 12, 31, 23, 59), ("fajr", date(2028, 1, 1)))
        self.assertEqual(self.next(cfg, 2028, 2, 28, 23, 59), ("fajr", date(2028, 2, 29)))

    def test_disabled_prayers_are_skipped(self):
        cfg = self.settings("[play]\nfajr = no\n")
        self.assertEqual(self.next(cfg, 2027, 1, 1, 0, 0), ("dhuhr", date(2027, 1, 1)))

    def test_all_prayers_disabled(self):
        cfg = self.settings("[play]\n" + "".join(f"{p} = no\n" for p in azan.PRAYERS))
        with self.assertRaises(SystemExit):
            self.next(cfg, 2027, 1, 1, 0, 0)


class RunTest(AzanTest):
    """The service loop, with play() replaced."""

    def run_service(self, *when, hours):
        self.set_clock(*when, stop_after=timedelta(hours=hours))
        played = []

        def play(prayer, cfg, due, key):
            self.assertLessEqual(azan.time.time(), due)
            played.append(key)
            azan.save_state(last_played=key)
            azan.time.sleep(200)

        self.patch("play", play)
        self.patch("wait_for_clock", lambda: None)
        self.patch("make_server", lambda cfg: None)
        with self.assertRaises(Stop):
            azan.run(self.settings("[speaker]\nname = Kitchen\n"))
        return played

    def test_plays_each_prayer_once_a_day(self):
        days = [f"2027-01-0{d} {p}" for d in (1, 2) for p in azan.PRAYERS]
        self.assertEqual(self.run_service(2027, 1, 1, 0, 0, hours=47), days)

    def test_restart_just_before_the_azan_still_plays_it(self):
        self.assertEqual(self.run_service(2027, 1, 1, 13, 38, 50, hours=1), ["2027-01-01 dhuhr"])

    def test_restart_does_not_play_twice(self):
        azan.save_state(last_played="2027-01-01 dhuhr")
        self.assertEqual(self.run_service(2027, 1, 1, 13, 39, 30, hours=1), [])

    def test_too_late_is_skipped(self):
        self.assertEqual(self.run_service(2027, 1, 1, 13, 45, hours=1), [])


class PretendSpeaker:
    """Acts like a connected speaker that plays for a minute, or refuses to play."""

    def __init__(self, works=True, someone_sets_volume=None):
        self.works, self.someone_sets_volume = works, someone_sets_volume
        self.status = SimpleNamespace(volume_muted=False, volume_level=0.8)
        self.socket_client = SimpleNamespace(is_alive=lambda: True)
        self.media_controller = PretendMedia(self)
        self.played_at_volume = []

    def set_volume(self, level):
        self.status.volume_level = level

    def disconnect(self, timeout):
        pass


class PretendMedia:
    def __init__(self, speaker):
        self.speaker, self.url = speaker, None

    def play_media(self, url, *args, **kwargs):
        self.url, self.started = url, azan.time.time()
        self.speaker.played_at_volume.append(self.speaker.status.volume_level)
        if self.speaker.someone_sets_volume is not None:
            self.speaker.set_volume(self.speaker.someone_sets_volume)

    @property
    def status(self):
        state, reason = "PLAYING", None
        if not self.speaker.works:
            state, reason = "IDLE", "ERROR"
        elif self.url and azan.time.time() - self.started > 60:
            state, reason = "IDLE", "FINISHED"
        return SimpleNamespace(content_id=self.url, player_state=state, idle_reason=reason)


class PlayTest(AzanTest):
    def play(self, speaker, connect_errors=0):
        """Plays Fajr due in 20 seconds. Returns whether it worked."""
        clock = self.set_clock(2027, 1, 1, 7, 38, 40)
        self.due, self.attempts = clock.time() + 20, 0
        device = SimpleNamespace(friendly_name="Kitchen", host="192.0.2.1")
        search = mock.MagicMock()
        search.return_value.__enter__.return_value.choose.return_value = device
        search.return_value.__exit__.return_value = False

        def connect(search, device):
            self.attempts += 1
            if self.attempts <= connect_errors:
                raise RuntimeError("no answer")
            return speaker

        self.patch("Search", search)
        self.patch("connect", connect)
        self.patch("my_address", lambda host: "192.0.2.2")
        return azan.play("fajr", self.settings("[volume]\nfajr = 3\n"), self.due, "today fajr")

    def test_plays_on_time_and_restores_the_volume(self):
        speaker = PretendSpeaker()
        self.assertTrue(self.play(speaker))
        media = speaker.media_controller
        self.assertRegex(media.url, r"^http://192\.0\.2\.2:8765/Fajar\.mp3\?\d+$")
        self.assertAlmostEqual(media.started, self.due, delta=1)
        self.assertEqual(speaker.played_at_volume, [0.3])
        self.assertEqual(speaker.status.volume_level, 0.8)
        self.assertEqual(azan.load_state()["last_played"], "today fajr")

    def test_leaves_the_volume_if_someone_changed_it(self):
        speaker = PretendSpeaker(someone_sets_volume=0.1)
        self.assertTrue(self.play(speaker))
        self.assertEqual(speaker.status.volume_level, 0.1)

    def test_retries_after_a_failed_connection(self):
        speaker = PretendSpeaker()
        self.assertTrue(self.play(speaker, connect_errors=2))
        self.assertEqual((self.attempts, len(speaker.played_at_volume)), (3, 1))

    def test_gives_up_after_the_limit(self):
        speaker = PretendSpeaker(works=False)
        self.assertFalse(self.play(speaker))
        self.assertGreater(self.attempts, 1)
        self.assertLessEqual(azan.time.time(), self.due + 120)
        self.assertEqual(speaker.status.volume_level, 0.8)
        self.assertEqual(azan.load_state(), {})

    def test_never_plays_again_once_it_has_started(self):
        speaker = PretendSpeaker()
        speaker.socket_client.is_alive = lambda: False      # connection lost while playing
        self.assertTrue(self.play(speaker))
        self.assertEqual(len(speaker.played_at_volume), 1)


class ServerTest(AzanTest):
    def setUp(self):
        super().setUp()
        cfg = self.settings("[advanced]\nport = 0\n")      # 0 picks any free port
        server = azan.make_server(cfg)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        cfg.port = server.server_address[1]
        self.cfg = cfg

    def get(self, path, **headers):
        with urlopen(Request(f"http://127.0.0.1:{self.cfg.port}{path}", headers=headers), timeout=5) as r:
            return r.status, r.read(), r.headers

    def test_whole_recording(self):
        status, body, headers = self.get("/Athan.mp3?123")
        self.assertEqual((status, body, headers["Content-Type"]), (200, b"0123456789", "audio/mpeg"))

    def test_part_of_a_recording(self):
        status, body, headers = self.get("/Athan.mp3", Range="bytes=2-4")
        self.assertEqual((status, body, headers["Content-Range"]), (206, b"234", "bytes 2-4/10"))
        self.assertEqual(self.get("/Athan.mp3", Range="bytes=7-")[1], b"789")

    def test_errors(self):
        for path, headers, code in (("/settings.ini", {}, 404), ("/../settings.ini", {}, 404),
                                    ("/Athan.mp3", {"Range": "bytes=50-"}, 416)):
            with self.subTest(path), self.assertRaises(HTTPError) as caught:
                self.get(path, **headers)
            self.assertEqual(caught.exception.code, code)
            caught.exception.close()

    def test_running_server_is_recognised(self):
        self.assertTrue(azan.server_already_running(self.cfg))


if __name__ == "__main__":
    unittest.main()
