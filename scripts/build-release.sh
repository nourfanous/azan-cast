#!/bin/bash
# Builds the download for each system into dist/:  azan-pi.zip and azan-ubuntu.zip
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
rm -rf dist
for system in pi ubuntu; do
  out="dist/azan-$system"
  mkdir -p "$out"
  git ls-files src | xargs cp --parents -t "$out"     # only files that are in git
  cp "$system/install.sh" "$system/README.md" "$out/"
  (cd dist && zip -qr "azan-$system.zip" "azan-$system")
done
echo "Built version $(cat src/VERSION):"
ls -lh dist/*.zip
