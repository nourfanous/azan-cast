# Azan on a Raspberry Pi

[Back to the main README](https://github.com/nourfanous/azan-cast#readme)

## What you need

- A Raspberry Pi with Wi-Fi or a network cable. The original Pi Zero has no Wi-Fi; the Zero W, WH and 2 W do.
- Raspberry Pi OS Bookworm or Trixie.
- A Google speaker on the same network.
- An internet connection. The Pi has no clock battery, so it gets the time from the internet.

## Install

1. Download `azan-pi.zip` from the [latest release](https://github.com/nourfanous/azan-cast/releases/latest).

   If you downloaded it on another computer, copy it to the Pi. Replace `pi@raspberrypi.local` with your Pi's user and name:

   ```bash
   scp azan-pi.zip pi@raspberrypi.local:
   ```

2. In a terminal on the Pi, go to the folder that has the zip and unpack it:

   ```bash
   python3 -m zipfile -e azan-pi.zip .
   ```

3. Install it. This can take 10 minutes or more on a Pi Zero. Use your normal user, without `sudo`; it asks for your password when needed:

   ```bash
   bash azan-pi/install.sh
   ```

4. Check that it works. This plays the azan on your speaker now:

   ```bash
   cd ~/azan && ./azan test
   ```

The azan now plays by itself at each prayer time, also after a restart. The program is in `~/azan`, so you can delete the download.

## Everyday commands

Run these from the `~/azan` folder (`cd ~/azan`):

| Command | What it does |
| --- | --- |
| `./azan test` | Play the azan now |
| `./azan test fajr` | Play the Fajr azan now |
| `./azan stop` | Stop an azan that is playing |
| `./azan speakers` | List the speakers on the network |
| `./azan forget` | Forget the chosen speaker and search again |
| `./azan today` | Show today's times |
| `./azan version` | Show the installed version |
| `./azan update` | Install the latest version |
| `./azan update --check` | Only see if there is a newer version |

## Settings

Open the settings to change the volume for each prayer, pick a speaker or skip a prayer:

```bash
nano ~/azan/settings.ini
```

Then apply your changes:

```bash
sudo systemctl restart azan
```

If you don't name a speaker, the first one found is used and remembered.

## Update to a newer version

```bash
cd ~/azan && ./azan update
```

This installs the latest version if you don't have it yet. It restarts the program, so don't run it while the azan is playing.

Version 1.0.0 doesn't have this command. To update from it, download the new zip and follow the install steps again, once.

Your settings, chosen speaker and logs are kept. If a new version adds settings, the update lists them, and their defaults are used until you add them to `settings.ini`. All settings are explained in `settings.default.ini`.

The prayer times and the two MP3s are updated too, unless you replaced them with your own. In that case yours stay, and the new one is saved next to it with `.new` at the end of its name.

## Change the prayer times

Replace `~/azan/alrashid_prayer_times.csv` with a file that has the same columns, then run `sudo systemctl restart azan`.

## If the azan doesn't play

Look at the log first. There is one file per day, and files are deleted after 7 days:

```bash
tail -n 40 ~/azan/logs/azan-*.log
```

| The log says | What to do |
| --- | --- |
| `No speaker was found` | Put this computer on the same network as the speaker, not a guest network |
| `did not start playing`, with no `is downloading` line | A firewall is blocking port 8765 |
| `Waiting for the correct time` | There is no internet connection |
| There is no log file | The program never started. Run `journalctl -u azan -n 50` to see why |

## Remove it

```bash
bash ~/azan/uninstall.sh
```

This removes the background service. To delete the program, settings and logs too, run `rm -r ~/azan`.
