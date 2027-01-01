# The install steps shared by every system. Not run directly: pi/install.sh and
# ubuntu/install.sh set the options below and then load this file.
#   PLATFORM         name shown to the user
#   PIP_NOTE         extra text for the slow step (optional)
#   SERVICES         services to enable and start
#   platform_setup   function for steps only that system needs
set -Eeuo pipefail
trap 'echo; echo "INSTALL FAILED at line $LINENO of ${BASH_SOURCE[0]##*/}. Please copy the text above and send it for help."' ERR

if [ "$(id -u)" = 0 ]; then
  echo "Please run this as your normal user, without sudo:  bash install.sh"; exit 1
fi
src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="$HOME/azan"
if [ "$(dirname "$src")" = "$dir" ] || [ "$src" = "$dir" ]; then
  echo "Please put the download somewhere other than $dir and run it from there."; exit 1
fi

new="$(cat "$src/VERSION")"
if [ -e "$dir/azan.py" ]; then
  old="$(cat "$dir/VERSION" 2>/dev/null || echo "an older version")"
  echo "Updating azan for $PLATFORM: $old -> $new"
else
  echo "Installing azan $new for $PLATFORM"
fi

echo "== 1/4 Installing system packages"
sudo apt-get update
sudo apt-get install -y python3 python3-venv
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
  echo "This system's Python is too old (3.11 or newer is needed). Please update the operating system."; exit 1; }

echo "== 2/4 Copying files to $dir"
mkdir -p "$dir"
cp "$src"/{VERSION,azan,azan.py,requirements.txt,uninstall.sh,alrashid_prayer_times.csv,Athan.mp3,Fajar.mp3} "$dir/"
[ -e "$dir/settings.ini" ] || cp "$src/settings.ini" "$dir/"
chmod +x "$dir/azan" "$dir/uninstall.sh"

echo "== 3/4 Installing the speaker library${PIP_NOTE:-}"
python3 -m venv "$dir/venv"
"$dir/venv/bin/pip" install --disable-pip-version-check -r "$dir/requirements.txt"
"$dir/azan" today

echo "== 4/4 Setting up the background service"
sudo tee /etc/systemd/system/azan.service >/dev/null <<UNIT
[Unit]
Description=Plays the azan on a Google speaker
Wants=network-online.target
After=network-online.target
StartLimitIntervalSec=0

[Service]
User=$(id -un)
WorkingDirectory=$dir
ExecStart=$dir/venv/bin/python $dir/azan.py run
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
UNIT
platform_setup
sudo systemctl daemon-reload
sudo systemctl enable "${SERVICES[@]}"
sudo systemctl restart "${SERVICES[@]}"
sleep 3
systemctl is-active --quiet azan.service

echo
echo "DONE. Azan $new is installed and will play by itself from now on, also after a restart."
echo "Try it now:   cd ~/azan && ./azan test"
echo "Read the log: tail -n 40 ~/azan/logs/azan-*.log"
