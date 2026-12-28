#!/bin/bash
set -euo pipefail
if [[ $# != 1 ]]; then echo "Usage: $0 verified.cube" >&2; exit 2; fi
cube=$(realpath -e "$1")
cd "$(dirname "$0")"
./build.sh
dest="$HOME/.local/share/itek"
mkdir -p "$dest" "$HOME/.config/systemd/user"
install -m 755 ../../build/itek-gamma "$dest/"
install -m 644 color.py ../../itek_hw.py "$dest/"
python3 "$dest/color.py" enroll "$cube"
install -m 644 itek-color.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable itek-color.service
systemctl --user restart itek-color.service
