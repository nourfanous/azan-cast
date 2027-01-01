# azan-cast

Plays the azan on a Google speaker at each prayer time. It runs as the systemd service `azan` on a Raspberry Pi or an Ubuntu PC, installed in `~/azan`. `README.md` has the repo layout and the release steps.

## How it fits together

- `src/azan.py` is the whole program: the service (`azan run`) and the other commands.
- `src/azan` is the launcher. It runs `azan.py` with the venv's Python, and `update.py` with the system's Python.
- `src/update.py` is `azan update`. It uses only the standard library, so it works when the venv is broken. It finds the latest GitHub release, asks, then runs that release's `install.sh`.
- `pi/install.sh` and `ubuntu/install.sh` set a few options, then load `src/install-common.sh`.

## Rules

- **The user's `settings.ini`:** installs and updates never change it, so old files must keep working. Give every new setting a `fallback` in `azan.py` with the same value as in `src/settings.ini`. Don't rename settings or change what their values mean.
- **The user's own files:** the installer keeps a timetable or MP3 that the user replaced, and saves the new one as `<name>.new`. It uses the checksums in `~/azan/.shipped` to tell.
- **`VERSION`:** the installer writes it near the end and removes it if the service doesn't start, so a failed update can be run again. Don't move it earlier.
- **New files in `src/`:** add them to the `cp` line in `src/install-common.sh`, or they won't be installed.
- **Dependencies:** don't add any without asking. Keep the code small and simple.
- **Docs:** `pi/README.md` and `ubuntu/README.md` are mostly the same text. Change both, and add user-visible changes to `CHANGELOG.md`.

## Testing

- Run all tests with `python3 -m unittest discover -s tests`. They use only the standard library, and stand-ins for the speaker, `sudo` and `systemctl`.
- Before opening a pull request, and before pushing more commits to one, commit everything, run all tests and fix any failure. Don't skip, delete or weaken a test to make it pass. A hook (`.claude/hooks/test-before-pr.sh`) enforces this when a pull request is opened with `gh`; don't work around it.
- Every pull request must add unit tests for the functionality it adds, and update tests for behaviour it changes. Before opening one, check the diff against `main` for new functionality without a test. If something can't be unit tested, say so and why in the pull request description.
- For other checks, use a temporary folder with a temporary `HOME`, and put stand-ins for `sudo` and `systemctl` first in `PATH`.
- Don't touch the real `~/azan` or the real `azan` service, and don't play on a real speaker without asking.
- Say what was not tested.

## Git

- This repo is public. Don't commit personal information. Commits must use a GitHub no-reply address: check `git config user.email` first, and check the author and committer of new commits before pushing.
- Merging on GitHub's website can add the account's own email address to the merge commit.
- Work on a branch and open a pull request. Merge, push a version tag or publish a release only when asked. Pushing a `v*` tag publishes a release.
