#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
dest="$HOME/.local/share/itek"
mkdir -p "$dest" "$HOME/.local/bin" "$HOME/.config/systemd/user"
install -m 644 itek_hw.py "$dest/"
install -m 755 itek-adaptive-od.py itek-ctl itek-scan "$dest/"
ln -sfn "$dest/itek-ctl" "$HOME/.local/bin/itek-ctl"
ln -sfn "$dest/itek-scan" "$HOME/.local/bin/itek-scan"
ln -sfn "$dest/itek-adaptive-od.py" "$HOME/.local/bin/itek-adaptive-od"
install -m 644 itek-adaptive-od.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable itek-adaptive-od.service
systemctl --user restart itek-adaptive-od.service
install -m 755 itek-hdr "$HOME/.local/bin/"
if command -v sdl2-config >/dev/null && command -v cc >/dev/null; then
    cc -Wall -O2 itek-pattern.c -o "$HOME/.local/bin/itek-pattern" $(sdl2-config --cflags --libs)
fi
