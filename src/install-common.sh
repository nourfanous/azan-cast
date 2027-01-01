# The install steps shared by every system. Not run directly: pi/install.sh and
# ubuntu/install.sh set the options below and then load this file.
#   PLATFORM         name shown to the user
#   SYSTEM           which download this is (azan-SYSTEM.zip), for "azan update"
#   PIP_NOTE         extra text for the slow step (optional)
#   SERVICES         services to enable and start
#   platform_setup   function for steps only that system needs
set -Eeuo pipefail
version_saved=
failed() {
  # Without a version number, "azan update" knows it has to install again.
  [ -z "$version_saved" ] || rm -f "$dir/VERSION"
  echo; echo "INSTALL FAILED at line $1 of $2. Please copy the text above and send it for help."
}
trap 'failed "$LINENO" "${BASH_SOURCE[0]##*/}"' ERR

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
cp "$src"/{azan,azan.py,update.py,requirements.txt,uninstall.sh} "$dir/"
echo "$SYSTEM" > "$dir/SYSTEM"
# The user's settings are never changed. The defaults go next to them for reference.
cp "$src/settings.ini" "$dir/settings.default.ini"
[ -e "$dir/settings.ini" ] || cp "$src/settings.ini" "$dir/"
# The prayer times and recordings are updated, unless the user put in their own.
# .shipped has the checksums of the files that came with the installed version.
data_files=(alrashid_prayer_times.csv Athan.mp3 Fajar.mp3)
checksum() { sha256sum "$1" | cut -d' ' -f1; }
for file in "${data_files[@]}"; do
  if [ -e "$dir/$file" ]; then
    current="$(checksum "$dir/$file")"
    if [ "$current" != "$(checksum "$src/$file")" ] && ! grep -qsxF "$current  $file" "$dir/.shipped"; then
      cp "$src/$file" "$dir/$file.new"
      echo "Kept your own $file. The one from this version is $file.new"
      continue
    fi
  fi
  cp "$src/$file" "$dir/"
  rm -f "$dir/$file.new"
done
(cd "$src" && sha256sum "${data_files[@]}") > "$dir/.shipped"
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
# Saved only now, so an install that stops earlier isn't taken for a finished one.
version_saved=yes
echo "$new" > "$dir/VERSION"
sudo systemctl daemon-reload
sudo systemctl enable "${SERVICES[@]}"
sudo systemctl restart "${SERVICES[@]}"
sleep 3
systemctl is-active --quiet azan.service

# Settings that are new in this version. Until they are added, their defaults are used.
"$dir/venv/bin/python" - "$dir" <<'PY'
import configparser, sys
mine, default = (configparser.ConfigParser(interpolation=None) for _ in range(2))
mine.read(sys.argv[1] + "/settings.ini", encoding="utf-8")
default.read(sys.argv[1] + "/settings.default.ini", encoding="utf-8")
new = [f"  [{s}] {k} = {v}" for s in default.sections() for k, v in default.items(s) if not mine.has_option(s, k)]
if new:
    print("\nSettings you don't have in settings.ini yet (these defaults are used until you add them):")
    print("\n".join(new))
    print("They are explained in ~/azan/settings.default.ini")
PY

echo
echo "DONE. Azan $new is installed and will play by itself from now on, also after a restart."
echo "Try it now:   cd ~/azan && ./azan test"
echo "Read the log: tail -n 40 ~/azan/logs/azan-*.log"
