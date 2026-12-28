# Optional Hyprland integration

The DRM service works without this example. The additional service uses Hyprland IPC to detect games and change the display mode. It is separate from the Linux installer.

Check `hyprctl monitors` first. The example assumes **DP-2, 2560×1440, position 0×0, scale 1, no rotation**, with 143.97 Hz and 240 Hz available. Edit `PRIMARY_MONITOR` and both Lua expressions in [hypr-auto-power](hypr-auto-power) together if your layout differs. The helper uses application heuristics. Wine applications and some launchers can trigger gaming mode.

From the repository root, after checking for an existing service of the same name, install the example as your desktop user. Keep a backup of any existing local version.

```bash
install -Dm755 examples/hyprland/hypr-auto-power ~/.local/bin/hypr-auto-power
install -Dm644 examples/hyprland/hypr-auto-power.service ~/.config/systemd/user/hypr-auto-power.service
systemctl --user daemon-reload
systemctl --user enable --now hypr-auto-power.service
itek-ctl refresh auto
```

The helper checks the refresh policy under the user's iTek state directory. With `auto`, exiting a game starts a 30-second grace period. A new game cancels the pending return to 144 Hz. `smooth` holds 240 Hz and `eco` holds 144 Hz. Use `systemctl --user disable --now hypr-auto-power.service` to stop the helper and reapply your normal monitor settings.

Power management is optional. The example leaves system power settings alone by default. A systemd user override can set `ITEK_POWER_PROFILES=1` for powerprofilesctl and `ITEK_GPU_DPM_PATH` to the intended GPU's writable performance-level file. Do not copy a PCI address from another machine.

## Fullscreen HDR

On the tested Hyprland Lua setup, enable **HDR Auto** in the monitor OSD and add the following user configuration to request automatic HDR10 PQ output for fullscreen HDR surfaces and compress highlights above the panel's native range (`limited` avoids the hard 600–1000 nit clipping of `off` while keeping ~59% more peak brightness than `on`):

```lua
hl.config({ render = { cm_auto_hdr = 1 } })

hl.window_rule({
  name = "itek-hdr-highlights",
  match = { fullscreen = true, workspace = "m[DP-2]" },
  tonemap = "limited",
})
```

Check `hyprctl getoption render:cm_auto_hdr` and `hyprctl configerrors` after reloading. Use `itek-hdr FILE` to play a known HDR sample and compare `itek-ctl status` during and after playback. To revert, restore your previous option. Output mode and HDR transitions may interrupt video briefly.
