# azan-cast

Plays the azan on a Google speaker at each of the five prayer times. It runs in the background on a Raspberry Pi or an Ubuntu PC on your home network.

- Finds your Google speaker by itself, or uses the speaker or group you name
- Has a separate recording for Fajr, and a volume and on/off setting for each prayer
- Puts the speaker's volume back afterwards

## Download and install

| Your computer | Download | Instructions |
| --- | --- | --- |
| Raspberry Pi | `azan-pi.zip` | [Raspberry Pi README](pi/README.md) |
| Ubuntu PC | `azan-ubuntu.zip` | [Ubuntu README](ubuntu/README.md) |

Both files are on the [latest release](https://github.com/nourfanous/azan-cast/releases/latest) page. Older versions are under [all releases](https://github.com/nourfanous/azan-cast/releases), and [CHANGELOG.md](CHANGELOG.md) lists what changed in each one.

Not sure which to use? A Raspberry Pi suits this best, because it can stay on all day. A PC has to be on and awake at prayer times.

## Before you install: location

The prayer times come from a timetable, `src/alrashid_prayer_times.csv`, and the clock is set to UTC-6 all year for Alberta. Anywhere else, change both the timetable and `utc_offset_hours` in `settings.ini`. The offset is a fixed number, so it doesn't follow daylight saving time.

## Install from the source code

```bash
git clone https://github.com/nourfanous/azan-cast.git
```

Then run `bash azan-cast/pi/install.sh` or `bash azan-cast/ubuntu/install.sh`. Don't clone into `~/azan`, because that is where the program gets installed.

## What's in this repo

| Path | What it is |
| --- | --- |
| `src/` | The program, settings, prayer times and recordings, shared by every system |
| `pi/`, `ubuntu/` | The installer and README for each system |
| `tests/` | The tests. They are not part of the downloads |
| `scripts/build-release.sh` | Builds the zip files into `dist/` |
| `.github/workflows/release.yml` | Publishes a release when a version tag is pushed |

## Run the tests

```bash
python3 -m unittest discover -s tests
```

They need nothing installed and don't touch a real speaker or an installed copy. Every pull request must pass all of them, and must add unit tests for any functionality it adds.

## Change the settings file

An update never changes a user's `settings.ini`, so new versions have to work with old files:

- Give every new setting a `fallback` in `azan.py`, with the same value as in `src/settings.ini`.
- Don't rename a setting or change what its values mean. Add a new one, and keep reading the old one.

## Release a new version

Versions are numbered like `1.2.3`: raise the last number for fixes, the middle one for new features, and the first one when people have to change something themselves.

1. Put the new number in `src/VERSION`.
2. Add a section for it at the top of `CHANGELOG.md`.
3. Commit and push to `main`.
4. Tag it and push the tag, for example:

   ```bash
   git tag v1.1.0 && git push origin v1.1.0
   ```

GitHub then builds both zip files and publishes the release.
