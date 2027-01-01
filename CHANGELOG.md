# Changelog

## 1.1.0

To update from 1.0.0, download the new zip and install it by hand once. After that, use `./azan update`.

- New `./azan update` command that installs the latest version, and `./azan update --check` to only look for one
- Updates list any settings that are new, and `settings.default.ini` explains all of them
- Updates keep your own prayer times and recordings if you replaced them
- On Ubuntu, updates no longer ask about the firewall again, or turn sleep blocking back on if you turned it off

## 1.0.0

First version.

- Plays the azan on a Google speaker at each prayer time
- Installers for Raspberry Pi and Ubuntu
- Volume and on/off setting for each prayer, and a separate Fajr recording
- Commands to test, stop, list speakers, and show today's times and the installed version
