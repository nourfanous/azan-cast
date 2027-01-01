#!/usr/bin/env python3
"""Plays the azan on a Google speaker at each prayer time.

  azan run             run forever (the background service does this)
  azan test [prayer]   play the azan now (add "fajr" for the Fajr one)
  azan stop            stop an azan that is playing
  azan speakers        list the speakers on the network
  azan forget          forget the remembered speaker and search again
  azan today           show today's times
  azan version         show the installed version
  azan update          install the latest version (--check only looks for one)
"""
import configparser
import csv
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from urllib.request import urlopen

import pychromecast
from pychromecast import dial
from pychromecast.discovery import CastBrowser, SimpleCastListener
from zeroconf import Zeroconf

HERE = Path(__file__).resolve().parent
LOG_DIR = HERE / "logs"
STATE_FILE = HERE / "state.json"
VERSION_FILE = HERE / "VERSION"
PRAYERS = ["fajr", "dhuhr", "asr", "maghrib", "isha"]
SEARCH_SECONDS = 10     # how long to look for speakers
PREPARE_SECONDS = 30    # connect this long before the azan, so it starts on time
MAX_PLAY_SECONDS = 900
log = logging.getLogger("azan")


# ---------- settings, state and prayer times ----------

class Settings:
    def __init__(self):
        c = configparser.ConfigParser(inline_comment_prefixes=None)
        if not c.read(HERE / "settings.ini", encoding="utf-8"):
            raise SystemExit(f"Can't find {HERE / 'settings.ini'}")
        self.speaker = c.get("speaker", "name", fallback="").strip()
        self.volume = {p: min(10, max(0, c.getfloat("volume", p, fallback=5))) / 10 for p in PRAYERS}
        self.enabled = {p: c.getboolean("play", p, fallback=True) for p in PRAYERS}
        other = c.get("audio", "other", fallback="Athan.mp3").strip()
        fajr = c.get("audio", "fajr", fallback="Fajar.mp3").strip()
        self.audio = {p: fajr if p == "fajr" else other for p in PRAYERS}
        self.tz = timezone(timedelta(hours=c.getfloat("advanced", "utc_offset_hours", fallback=-6)))
        self.give_up = c.getfloat("advanced", "give_up_minutes", fallback=2) * 60
        self.keep_days = c.getint("advanced", "keep_logs_days", fallback=7)
        self.port = c.getint("advanced", "port", fallback=8765)
        for name in set(self.audio.values()):
            if not (HERE / name).is_file():
                raise SystemExit(f"Audio file missing: {HERE / name}")


def version():
    try:
        return VERSION_FILE.read_text().strip()
    except OSError:
        return "unknown"


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(**changes):
    state = {k: v for k, v in {**load_state(), **changes}.items() if v is not None}
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1))
    os.replace(tmp, STATE_FILE)


def times_for(day, tz):
    """The day's azan times as {prayer: datetime}, from the CSV."""
    with open(HERE / "alrashid_prayer_times.csv", newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if (int(row["month"]), int(row["day"])) == (day.month, day.day):
                return {p: datetime.combine(day, datetime.strptime(row[p], "%H:%M").time(), tz)
                        for p in PRAYERS}
    raise ValueError(f"No row for {day:%B %d} in alrashid_prayer_times.csv")


# ---------- logs: one file per day, old ones deleted ----------

class DailyLog(logging.Handler):
    def __init__(self, tz, keep_days):
        super().__init__()
        self.tz, self.keep_days = tz, keep_days
        self.day = self.file = None
        LOG_DIR.mkdir(exist_ok=True)

    def emit(self, record):
        try:
            now = datetime.fromtimestamp(record.created, self.tz)
            if now.date() != self.day:
                if self.file:
                    self.file.close()
                self.day = now.date()
                self.file = open(LOG_DIR / f"azan-{self.day}.log", "a", encoding="utf-8")
                self.delete_old()
            self.file.write(f"{now:%Y-%m-%d %H:%M:%S} {record.levelname:<7} {self.format(record)}\n")
            self.file.flush()
        except Exception:
            self.handleError(record)

    def delete_old(self):
        for path in LOG_DIR.glob("azan-*.log"):
            m = re.fullmatch(r"azan-(\d{4}-\d\d-\d\d)\.log", path.name)
            if m and self.day - date.fromisoformat(m[1]) > timedelta(days=self.keep_days):
                path.unlink(missing_ok=True)


def start_logging(cfg):
    root = logging.getLogger()
    root.setLevel(logging.WARNING)      # libraries: problems only
    log.setLevel(logging.INFO)
    root.addHandler(DailyLog(cfg.tz, cfg.keep_days))
    if sys.stdout.isatty():
        screen = logging.StreamHandler(sys.stdout)
        screen.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(screen)


# ---------- web server the speaker downloads the MP3 from ----------

def make_server(cfg):
    allowed = {f"/{name}": HERE / name for name in cfg.audio.values()}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def do_HEAD(self):
            self.respond(body=False)

        def do_GET(self):
            self.respond(body=True)

        def respond(self, body):
            path = unquote(urlsplit(self.path).path)
            if path == "/azan-check":
                data = b"azan"
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if body:
                    self.wfile.write(data)
                return
            if path not in allowed:
                self.send_error(404)
                return
            size = allowed[path].stat().st_size
            start, end, code = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            if m:
                start, end, code = int(m[1]), min(int(m[2] or size - 1), size - 1), 206
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            self.send_response(code)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Access-Control-Allow-Origin", "*")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if body:
                log.info("%s is downloading %s", self.client_address[0], path[1:])
                with open(allowed[path], "rb") as f:
                    f.seek(start)
                    left = end - start + 1
                    while left and (chunk := f.read(min(65536, left))):
                        self.wfile.write(chunk)
                        left -= len(chunk)

        def log_message(self, *args):
            pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            # Speakers often hang up early once they have what they need.
            if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
                log.exception("Web server problem with %s", client_address[0])

    server = Server(("0.0.0.0", cfg.port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def server_already_running(cfg):
    try:
        with urlopen(f"http://127.0.0.1:{cfg.port}/azan-check", timeout=3) as r:
            return r.read() == b"azan"
    except OSError:
        return False


def my_address(speaker_host):
    """This computer's address on the network the speaker is on."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((speaker_host, 9))
        return s.getsockname()[0]


# ---------- finding and playing on the speaker ----------

class Search:
    """Looks for Google Cast devices. Use as: with Search() as s: ..."""

    def __enter__(self):
        self.zc = Zeroconf()
        self.browser = CastBrowser(SimpleCastListener(), self.zc)
        self.browser.start_discovery()
        return self

    def __exit__(self, *exc):
        self.browser.stop_discovery()
        self.zc.close()

    def devices(self):
        """Devices in the order they answered."""
        return list(self.browser.devices.values())

    def wait_for(self, wanted=None):
        end = time.monotonic() + SEARCH_SECONDS
        while time.monotonic() < end:
            if wanted:
                for d in self.devices():
                    if wanted(d):
                        return d
            time.sleep(0.25)
        return None

    def kind(self, device):
        """'audio' for a speaker, 'group' for a speaker group, 'cast' for a TV or display."""
        if device.cast_type:        # known model, no need to ask the device
            return device.cast_type
        try:
            return dial.get_cast_type(device, self.zc, timeout=5).cast_type
        except Exception:
            return "unknown"

    def describe(self):
        return [f"{d.friendly_name} ({d.model_name}, {KINDS.get(k := self.kind(d), k)}, {d.host})"
                for d in self.devices()]

    def choose(self, cfg):
        saved = load_state().get("speaker")
        if cfg.speaker:
            found = self.wait_for(lambda d: (d.friendly_name or "").strip().lower() == cfg.speaker.lower())
            missing = f'Speaker "{cfg.speaker}" from settings.ini was not found'
        elif saved:
            found = self.wait_for(lambda d: str(d.uuid) == saved["uuid"])
            missing = (f'Remembered speaker "{saved["name"]}" was not found '
                       '(if it is gone for good, run: ./azan forget)')
        else:
            self.wait_for()
            found = next((d for d in self.devices() if self.kind(d) == "audio"), None)
            missing = "No speaker was found"
            if found:
                log.info("Devices found: %s", "; ".join(self.describe()))
                log.info('Chose the first speaker, "%s", and will keep using it', found.friendly_name)
                save_state(speaker={"uuid": str(found.uuid), "name": found.friendly_name})
        if not found:
            raise RuntimeError(f"{missing}. Devices on the network: {'; '.join(self.describe()) or 'none'}")
        return found


KINDS = {"audio": "speaker", "group": "speaker group", "cast": "TV or display"}


def wait_until(check, seconds):
    end = time.monotonic() + seconds
    while not (ok := check()) and time.monotonic() < end:
        time.sleep(0.25)
    return ok


def connect(search, device):
    cast = pychromecast.get_chromecast_from_cast_info(device, search.zc, tries=2, retry_wait=2, timeout=10)
    try:
        cast.wait(timeout=20)
        if cast.status is None:
            raise RuntimeError(f'"{device.friendly_name}" did not answer')
    except Exception:
        cast.disconnect(timeout=5)
        raise
    return cast


def playing_azan(cast, cfg):
    """True if this speaker is already playing one of our MP3s."""
    s = cast.media_controller.status
    name = unquote(urlsplit(s.content_id or "").path).lstrip("/")
    return s.player_state in ("PLAYING", "BUFFERING") and name in cfg.audio.values()


def play_once(prayer, cfg, due, key):
    """One attempt. Raises if the azan could not be started."""
    with Search() as search:
        device = search.choose(cfg)
        cast = connect(search, device)
        try:
            name, media = device.friendly_name, cast.media_controller
            log.info('Connected to "%s" (%s)', name, device.host)
            if due:
                time.sleep(max(0, due - time.time()))
            if cast.status.volume_muted:
                log.warning('"%s" is muted, so the azan may be silent', name)
            old, want = cast.status.volume_level, cfg.volume[prayer]
            # The number makes each attempt's link unique, so an old status can't be mistaken for this one.
            url = f"http://{my_address(device.host)}:{cfg.port}/{quote(cfg.audio[prayer])}?{int(time.time())}"
            cast.set_volume(want)
            try:
                media.play_media(url, "audio/mpeg", title=f"Azan - {prayer.capitalize()}", stream_type="BUFFERED")
                ours = lambda: media.status.content_id == url
                failed = lambda: ours() and media.status.idle_reason == "ERROR"
                wait_until(lambda: failed() or (ours() and media.status.player_state == "PLAYING"), 25)
                if failed() or not ours() or media.status.player_state != "PLAYING":
                    raise RuntimeError(
                        f'"{name}" did not start playing {url} (state: {media.status.player_state}, '
                        f'reason: {media.status.idle_reason}). If there is no "is downloading" line above, '
                        "a firewall is probably blocking the speaker")
                began = time.monotonic()
                log.info('PLAYING %s azan on "%s" at volume %g of 10', prayer, name, want * 10)
                # The azan has started: from here on, never retry, or it would play twice.
                if key:
                    save_state(last_played=key)
                while time.monotonic() - began < MAX_PLAY_SECONDS:
                    if not cast.socket_client.is_alive():
                        log.warning('Lost the connection to "%s" while the azan was playing', name)
                        break
                    s = media.status
                    if not ours() or s.player_state in ("IDLE", "UNKNOWN"):
                        done = ours() and s.idle_reason == "FINISHED"
                        log.info("Azan %s after %d seconds", "finished" if done else "was stopped early",
                                 time.monotonic() - began)
                        break
                    time.sleep(0.5)
            finally:
                try:
                    # Leave the volume alone if somebody changed it during the azan.
                    if abs(cast.status.volume_level - want) < 0.02:
                        cast.set_volume(old)
                        log.info("Volume back to %g of 10", round(old * 10, 1))
                except Exception as e:
                    log.warning("Could not restore the volume: %s", e)
        finally:
            cast.disconnect(timeout=5)


def play(prayer, cfg, due=None, key=None):
    """Play the azan, retrying until the give-up time. Returns True if it worked."""
    deadline = (due or time.time()) + cfg.give_up
    attempt = 1
    while True:
        try:
            play_once(prayer, cfg, due, key)
            return True
        except Exception as e:
            log.warning("Attempt %d failed: %s", attempt, e or type(e).__name__)
            log.debug("Details", exc_info=True)
        attempt += 1
        if time.time() + 5 > deadline:
            log.error("GAVE UP on the %s azan", prayer)
            return False
        time.sleep(5)


# ---------- the schedule ----------

def wait_for_clock():
    """A Raspberry Pi has no clock battery: its time is wrong until it reaches the internet."""
    if not shutil.which("timedatectl"):
        return
    has_battery = Path("/dev/rtc0").exists()
    started, last_note = time.monotonic(), None
    while True:
        try:
            r = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                               capture_output=True, text=True, timeout=20)
            if r.returncode or r.stdout.strip() == "yes":
                return
        except (OSError, subprocess.TimeoutExpired):
            return
        waited = time.monotonic() - started
        if has_battery and waited > 300:
            log.warning("The clock has not been checked against the internet; using the computer's own clock")
            return
        if last_note is None or waited - last_note > 600:
            log.info("Waiting for the correct time from the internet")
            last_note = waited
        time.sleep(5)


def upcoming(after, cfg):
    """The first enabled azan later than `after`."""
    for n in range(8):
        for prayer, when in times_for(after.date() + timedelta(days=n), cfg.tz).items():
            if when > after and cfg.enabled[prayer]:
                return prayer, when
    raise SystemExit("Every prayer is turned off in settings.ini")


def run(cfg):
    log.info("---- Azan %s started (%s) ----", version(), socket.gethostname())
    wait_for_clock()
    make_server(cfg)
    if not cfg.speaker and not load_state().get("speaker"):
        try:
            with Search() as s:
                s.choose(cfg)
        except Exception as e:
            log.warning("%s. Will search again at the next azan", e)
    lead = PREPARE_SECONDS
    # Start slightly in the past, so a restart right at prayer time doesn't miss it.
    done_until = datetime.now(cfg.tz) - timedelta(seconds=cfg.give_up)
    shown_day = shown_next = None
    before = time.time()
    while True:
        now = datetime.now(cfg.tz)
        if time.time() - before > 120:
            log.warning("The computer was asleep or its clock jumped by %d minutes", (time.time() - before) // 60)
        elif before - time.time() > 120:
            log.warning("The clock moved back by %d minutes", (before - time.time()) // 60)
            done_until = now
        before = time.time()
        if now.date() != shown_day:
            shown_day = now.date()
            log.info("Times for %s: %s", f"{now:%A %B %d}", ", ".join(
                f"{p} {t:%H:%M}" + ("" if cfg.enabled[p] else " (off)")
                for p, t in times_for(shown_day, cfg.tz).items()))
        prayer, when = upcoming(done_until, cfg)
        key = f"{when:%Y-%m-%d} {prayer}"
        left = (when - now).total_seconds()
        if left < -cfg.give_up:
            log.warning("MISSED %s azan (%s): too late to play it now", prayer, f"{when:%a %H:%M}")
            done_until = when
        elif left <= lead:
            done_until = when
            if load_state().get("last_played") == key:
                log.info("%s azan was already played before the restart", prayer)
                continue
            log.info("Preparing the %s azan for %s", prayer, f"{when:%H:%M}")
            play(prayer, cfg, when.timestamp(), key)
            before = time.time()
        else:
            if key != shown_next:
                shown_next = key
                log.info("Next azan: %s at %s", prayer, f"{when:%a %H:%M}")
            time.sleep(min(20, max(0.5, left - lead)))


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "help"
    if command in ("version", "--version"):
        print(version())
        return 0
    if command not in ("run", "test", "stop", "speakers", "forget", "today"):
        print(__doc__)
        return 0 if command in ("help", "-h", "--help") else 2
    cfg = Settings()
    if command == "today":
        for p, t in times_for(datetime.now(cfg.tz).date(), cfg.tz).items():
            print(f"{p:<8} {t:%H:%M}" + ("" if cfg.enabled[p] else "  (off)"))
        return 0
    start_logging(cfg)
    # Stop cleanly when the service is stopped, so the volume is put back.
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    if command == "run":
        try:
            run(cfg)
        except Exception:
            log.exception("The program crashed and will be restarted")
            return 1
    elif command == "test":
        prayer = sys.argv[2].lower() if len(sys.argv) > 2 else "dhuhr"
        if prayer not in PRAYERS:
            print("Choose one of:", ", ".join(PRAYERS))
            return 2
        log.info("Test: playing the %s azan now", prayer)
        print("Connecting to the speaker, this can take up to 30 seconds...")
        if not server_already_running(cfg):
            make_server(cfg)
        return 0 if play(prayer, cfg) else 1
    elif command == "forget":
        save_state(speaker=None)
        print("Forgotten. Now run: sudo systemctl restart azan")
    else:
        with Search() as s:
            if command == "speakers":
                print(f"Searching for {SEARCH_SECONDS} seconds...")
                s.wait_for()
                print("\n".join(s.describe()) or "Nothing found. Is this computer on the same Wi-Fi as the speakers?")
                chosen = cfg.speaker or load_state().get("speaker", {}).get("name")
                print(f"In use: {chosen or 'none yet'}")
            else:
                cast = connect(s, s.choose(cfg))
                cast.media_controller.update_status()
                time.sleep(1)
                if playing_azan(cast, cfg):
                    cast.quit_app()
                    log.info("Azan stopped with the stop command")
                else:
                    print("No azan is playing.")
                cast.disconnect(timeout=5)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except RuntimeError as err:
        sys.exit(str(err))
