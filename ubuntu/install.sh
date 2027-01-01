#!/bin/bash
# Installs the azan program for: Ubuntu PC
# Run as your normal user:  bash install.sh
# Running it again updates the program and keeps your settings and logs.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -d "$here/src" ] || here="$(dirname "$here")"    # in the git repo, src is one folder up

PLATFORM="Ubuntu"
SYSTEM=ubuntu
SERVICES=(azan.service azan-keep-awake.service)

platform_setup() {
  # If the user turned this off to let the PC sleep, an update leaves it off.
  if [ -e /etc/systemd/system/azan-keep-awake.service ] && systemctl is-enabled --quiet azan.service &&
     ! systemctl is-enabled --quiet azan-keep-awake.service; then
    SERVICES=(azan.service)
  fi
  # A sleeping PC can't play the azan, so this blocks sleep while the service runs.
  sudo tee /etc/systemd/system/azan-keep-awake.service >/dev/null <<'UNIT'
[Unit]
Description=Keeps this PC awake so the azan can play

[Service]
ExecStart=/usr/bin/systemd-inhibit --what=sleep --who=Azan --why="Needs to play the azan on time" --mode=block sleep infinity
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
UNIT
  local firewall port answer net
  firewall="$(sudo ufw status 2>/dev/null || true)"
  port="$(sed -n 's/^port *= *\([0-9]*\).*/\1/p' "$dir/settings.ini")"
  port="${port:-8765}"
  # Ask only if the rule isn't there yet, so updates don't ask again.
  if grep -q "Status: active" <<<"$firewall" && ! grep -q "^$port/tcp .*# azan" <<<"$firewall"; then
    echo "The Ubuntu firewall is on. The speaker needs to reach this PC on port $port."
    read -r -p "Allow that from your home network only? [Y/n] " answer
    if [[ ! "$answer" =~ ^[Nn] ]]; then
      for net in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
        sudo ufw allow from "$net" to any port "$port" proto tcp comment azan
      done
    fi
  fi
}

. "$here/src/install-common.sh"
