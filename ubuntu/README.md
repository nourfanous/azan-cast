# Azan on Ubuntu

[Back to the main README](https://github.com/nourfanous/azan-cast#readme)

## What you need

- A PC with Ubuntu 24.04 or newer (Python 3.11 or newer is needed).
- A Google speaker on the same network.
- The PC has to be on at prayer times.

## Install

1. Download `azan-ubuntu.zip` from the [latest release](https://github.com/nourfanous/azan-cast/releases/latest). While the repo is private, sign in to GitHub with an account that has access.
2. In a terminal, go to the folder that has the zip and unpack it:

   ```bash
   python3 -m zipfile -e azan-ubuntu.zip .
   ```

3. Install it. Use your normal user, without `sudo`; it asks for your password when needed:

   ```bash
   bash azan-ubuntu/install.sh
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

Download the new zip and follow the install steps again. Your settings, chosen speaker and logs are kept.

The prayer times and the two MP3s are replaced by the ones in the new version. If you changed them, save a copy first.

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

## Sleep and firewall

- **Sleep:** the installer blocks sleep, because a sleeping PC can't play the azan. The screen can still turn off. Closing a laptop's lid still puts it to sleep. To allow sleep again, run `sudo systemctl disable --now azan-keep-awake`.
- **Firewall:** if Ubuntu's firewall is on, the installer asks to open port 8765 to your home network, so the speaker can download the azan.

## Remove it

```bash
bash ~/azan/uninstall.sh
```

This removes the background service. To delete the program, settings and logs too, run `rm -r ~/azan`.

If you let the installer open the firewall, those rules stay. Run `sudo ufw status numbered` to find the ones marked `azan`, and `sudo ufw delete <number>` to remove each one.
