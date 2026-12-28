# Per-display SDR correction on Wayland

This optional user service loads an [iTek RAW](../android/README.md) 1D LUT for the entire SDR output. It does not write monitor firmware or change picture controls. Use the same monitor settings as the measurement session. Changes to picture mode, gamma or contrast may invalidate the curve.

## Install after testing your own curve

The host needs Linux, libdrm, Python 3, user systemd with the Wayland session environment, a compiler, pkg-config, wayland-scanner and Wayland client headers. The compositor must provide wl_output v4 and wlr-gamma-control v1. The installer targets a single connected ITMF27T241QHD over DisplayPort. From the repository root run

```sh
python3 -m unittest -v optical_probe.wayland.test_color
./optical_probe/wayland/install.sh /path/to/verified.cube
python3 ~/.local/share/itek/color.py status
```

The installer builds the client, copies the helper and shared DRM module into ~/.local/share/itek, replaces the selected profile and local EDID fingerprint under $XDG_STATE_HOME/itek (default ~/.local/state/itek), then enables and restarts itek-color.service. It does not enable adaptive overdrive. Enrollment uses the first 128 EDID bytes. A different EDID requires re-enrollment. Do not use this with cloned EDIDs or ambiguous output names.

The loader accepts the 256-row export from measure.py, checks monotonicity and endpoints and limits deviations from identity to 10 code values. The client linearly interpolates the per-channel ramps at the size requested by the compositor. The status command compares the actual DRM table to the enrolled curve. A difference of zero means every entry matches. This verifies the digital path only.

## Control and rollback

```sh
systemctl --user stop itek-color.service
systemctl --user start itek-color.service
systemctl --user disable --now itek-color.service
```

Stopping releases gamma control. Starting applies the profile again. The last command also removes automatic startup. Only one gamma client can own an output at a time. Stop this service before using another gamma tool or a night filter that needs the same protocol.

The service polls DRM metadata every 0.5 seconds while active and retries every second while suspended. It releases the output on HDR or sleep and reacquires it in SDR. A short transition delay is expected. On the reference Hyprland session the second output remained untouched and the SDR table returned after fullscreen PQ playback.

For a new baseline or patch-only verification, stop the service first. To measure the active desktop path use `python3 optical_probe/android/measure.py --global-test --wait 120`. This mode leaves test RGB values untouched and marks the report as already corrected.

The bundled [wlr-gamma-control protocol XML](https://github.com/swaywm/wlr-protocols/blob/master/unstable/wlr-gamma-control-unstable-v1.xml) retains the upstream copyright and license in the file.
