#!/bin/bash
# Installs the azan program for: Raspberry Pi (including the Pi Zero W)
# Run as your normal user:  bash install.sh
# Running it again updates the program and keeps your settings and logs.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -d "$here/src" ] || here="$(dirname "$here")"    # in the git repo, src is one folder up

PLATFORM="Raspberry Pi"
SYSTEM=pi
PIP_NOTE=" (can take 10 minutes or more on a Pi Zero)"
SERVICES=(azan.service)
# Avoids a very long compile if no ready-made package exists for this Pi.
export SKIP_CYTHON=1

platform_setup() { :; }

. "$here/src/install-common.sh"
