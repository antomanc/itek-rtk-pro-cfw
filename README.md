# iTek-RTK Pro CFW

Custom 8051 firmware patches and Linux controls for one **iTek GGF 27″ QHD 240 Hz** monitor. The Linux service reads the actual display cadence during FreeSync, adjusts the monitor's overdrive over DisplayPort and checks the hardware gain register.

[Guida in italiano](docs/Guida.md) · [Hyprland example](examples/hyprland/README.md) · [Optical measurements and color calibration](optical_probe/README.md) · [TODO](TODO.md) · [MIT license](LICENSE)

| Tested hardware | Identification |
| --- | --- |
| Display | WAM ITMF27T241QHD, 2560 × 1440 |
| Main board | VP1812 Ver. 1.0, Realtek RTD2795 / RL6410 |
| Flash | EON EN25Q32, 4 MiB |
| Host | Linux, AMDGPU, Hyprland, DisplayPort |

**Start here if the display already runs CFW v2.** The Linux installer only installs host software. A stock monitor lacks the custom controls. This repository includes source code only. Different revisions may have incompatible firmware layouts.

## What worked on the test unit

With the output mode held at 239.998 Hz, a fullscreen SDL test requested three frame rates for four seconds each. The monitor reported changing vertical frequencies through VCP `0xAE`. The table shows representative readings after the controller settled.

| Test target | Monitor frequency | Hardware gain, out of 127 |
| ---: | ---: | ---: |
| 90 fps | 89.1 Hz | 46 |
| 180 fps | 181.5 Hz | 81 |
| 120 fps | 119.4 Hz | 55 |

These are register readings. Measuring ghosting, overshoot and pixel settling requires an optical probe. Gain values are starting points for this panel.

A separate fullscreen PQ clip switched DRM output signaling from SDR to PQ and back. This checks the signal path. Peak brightness, tone mapping and color accuracy remain unmeasured.

## Android RAW, SDR/HDR calibration, flicker and overdrive

A Galaxy Z Fold8 running Android 17 measured 21 patches three times each at baseline, on a first half-strength pass, and after a second measured refinement applied globally through the 4096-entry DRM gamma LUT. The camera used manual exposure within each pass.

| Relative SDR measurement | Baseline | First pass | Refined global LUT |
| --- | ---: | ---: | ---: |
| Median fitted gamma across RGB | 2.12 | 2.16 | 2.21 |
| Gamma by channel (R / G / B) | 2.120 / 2.073 / 2.166 | 2.156 / 2.139 / 2.184 | 2.208 / 2.208 / 2.231 |
| Mean channel spread, % of full scale | 2.73 | 1.63 | 0.89 |
| Mean absolute deviation from 2.2, % | 1.42 | 0.76 | 0.58 |

The phone estimates relative tone response; absolute white point, brightness, gamut and Delta E remain unknown.

### HDR10 PQ tone mapping (`hdr_probe.py`)

With the monitor set to **HDR Auto** and fullscreen HDR10 PQ / BT.2020 signaling active, three Hyprland tone-mapping modes were measured at matched 16.67 ms manual exposure:

| Hyprland `tonemap` | Normalized peak white (G) | 203 nit (% of peak) | 600 / 800 / 1000 nit (% of peak) | Max gray RGB spread |
| --- | ---: | ---: | --- | ---: |
| `on` (default) | 0.0113 | 57.5% | 87.7% / 95.2% / 100.1% | 0.0032 |
| `limited` (selected) | 0.0180 (+59%) | 66.7% | 95.5% / 98.2% / 99.8% | 0.0020 |
| `off` (monitor only) | 0.0227 | 52.8% | 99.9% / 99.9% / 99.9% (clipped) | 0.0263 |

`limited` preserves highlight separation through 1000 nit without the hard clipping of `off`, while delivering ~59% higher peak brightness and tighter RGB neutrality than `on`. See [examples/hyprland/README.md](examples/hyprland/README.md).

### Backlight flicker and 240 Hz overdrive scan

Using the camera's rolling-shutter 1D line-profile mode (`scan` in `Probe.java`):

- **Backlight flicker / PWM (20%, 50%, 100% OSD brightness at 200–1000 µs shutter):** detrended row RMS stayed at 0.38–0.52% (matching the orthogonal column noise floor of 0.34–0.49%), with max FFT periodic amplitude ≤ 0.13%. No low- or mid-frequency PWM flicker was detected.
- **Overdrive sweep at 240 Hz (moving 64↔192 stripes, 0.4 ms shutter, static reference overshoot 3.6% / transition 9.0%):**

| OD gain | Overshoot (`over_hi`) | Transition fraction | Edge steepness |
| --- | ---: | ---: | ---: |
| 50 | 1.95% | 13.48% | 0.047 |
| 70 | 2.98% | 12.50% | 0.046 |
| 82 (`-16`) | 4.88% | 10.94% | 0.052 |
| 90 (`-8`) | 6.82% | 10.16% | 0.057 |
| 98 (`auto`) | 8.59% | 9.57% | 0.055 |
| 106 (`+8`) | 14.17% | 8.98% | 0.057 |
| 114 (`+16`) | 20.93% | 8.79% | 0.062 |
| 127 (`max`) | 46.25% | 8.20% | 0.072 |

The automatic 240 Hz gain (`98`, `trim 0`) sits right at the physical overshoot knee; `itek-ctl trim -4` to `-8` can trim the remaining ~5% excess overshoot if preferred.

1. [Build the Android probe and measure your panel](optical_probe/android/README.md). No root, external light sensor or firmware flash required.
2. Export a candidate curve and verify it on a second pass. Keep reports, signing keys and panel-specific corrections local.
3. [Enable the optional per-output Wayland service](optical_probe/wayland/README.md) for all SDR applications. The standard Linux installer leaves it disabled.

See the [experiment checklist](TODO.md) for remaining tests.

## Run on Linux

You need Python 3, libdrm, user systemd, access to the DRM card and DP AUX I²C adapter, and `~/.local/bin` on your PATH. SDL2 development files and a C compiler enable the pattern utility. The HDR launcher uses mpv with Wayland and Vulkan.

```bash
git clone https://github.com/antomanc/itek-rtk-pro-cfw.git
cd itek-rtk-pro-cfw
python3 -m unittest -v test_itek
./itek-ctl status
./itek-ctl save
./install-linux.sh
```

Run as your desktop user. The installer replaces the named iTek tools and user service, then enables and restarts the daemon. The daemon can immediately set gamma 2.2 and overdrive. The save command above captures your SDR settings before that happens. Each save replaces the previous snapshot.

The tools select one matching DP EDID, discover its AUX bus and check the CFW version and capability bitmap before writes. The daemon and CLI share a lock. Stop the service before using a separate programming tool.

### Adaptive overdrive

Enable **Free Sync2** in the monitor menu and leave MPRT off for VRR testing. A fullscreen-only VRR policy normally reports inactive on the desktop. Check both the monitor flag and the driver's capability with `itek-ctl status`.

The daemon interpolates a gain curve from 60 through 240 Hz. With VRR active, it uses DRM scanout timestamps, a three-sample median, hysteresis and a rate limit of roughly one adjustment per second. It checks the panel frequency and reads back the gain. This runs on the host and requires no Hyprland session variable.

| Command | Effect |
| --- | --- |
| `itek-ctl watch` | Show the mode, measured scanout cadence, VRR and HDR flags |
| `itek-ctl trim -6` | Lower the automatic curve if bright trails appear. Use `trim 0` to reset |
| `itek-ctl od 68` | Hold a manual gain. `od off` disables the engine |
| `itek-ctl pause` | Suspend automatic writes while testing the display's own controls |
| `itek-ctl od auto` | Resume automatic control with the saved trim |
| `journalctl --user -u itek-adaptive-od -n 20` | Inspect recent changes and readback errors |
| `systemctl --user disable --now itek-adaptive-od` | Stop automatic adjustment and disable future starts |

### Picture controls and diagnostics

```bash
itek-ctl profile neutral
itek-ctl brightness 45
itek-ctl undo
itek-ctl restore
```

`undo` recalls the state before the last picture change. `restore` reads the explicit snapshot and recalculates automatic gain for the current refresh. The CLI verifies changes and attempts rollback on errors. The service suspends SDR adjustments when DRM signals HDR.

- **SDR presets** include `neutral`, `day`, `night`, `gaming`, `cinema`, `coding`, `punchy`, `vivid`, `stock` and the legacy `calibrated` preset. None includes measurements of your panel. `stock` only changes picture settings.
- **Test patterns** run with `itek-pattern vrr`, `itek-pattern motion` or `itek-pattern levels`. Start at 240 Hz for the full VRR sequence. Escape closes the test.
- **Scanout recording** with `itek-scan 15` saves 15 seconds of DRM timestamps under `$XDG_STATE_HOME/itek/scans` (default `~/.local/state/itek/scans`). It reports median, p95 and p99 intervals between consecutive scanouts and excludes sampling gaps. These numbers cannot measure input lag.
- **HDR playback** with `itek-hdr FILE` requests source color signaling in fullscreen mpv. Output switching depends on compositor support.
- **Optional refresh policies** use the [Hyprland helper](examples/hyprland/README.md). `itek-ctl refresh auto` selects 144 Hz on the desktop and 240 Hz for games with a 30-second hold. `smooth` holds 240 Hz and `eco` holds 144 Hz. A physical mode change can still blank the screen.

## Firmware reference

[build_cfw.py](build_cfw.py) adds a bank 2 dispatcher and a bank 11 DDC/CI extension. It patches the 200 Hz aspect ratio and selected physical dimensions in embedded EDIDs, sets the Omarchy boot tile map and reduces the splash timer from 3000 to 1200 ms. This timer does not measure total boot time.

| VCP | Access | Meaning |
| --- | --- | --- |
| `E0`, `EF` | Read | Firmware version and capabilities |
| `E1`, `E2` | Read/write | Overdrive gain 0–127, enable and hardware status |
| `E3`, `E4` | Read | PWM duty, gain at register `0x03A3` and requested brightness |
| `E5` | Read/write | Gamma preset, off or 1.8 / 2.0 / 2.2 / 2.4 |
| `E6`, `E7`, `E8` | Read/write | Picture mode, Ultra Vivid, dynamic contrast |
| `E9`, `EA` | Read | FreeSync setting and raw HDR-related byte. Check DRM separately for active signaling |

### Offline build

Keep a verified, complete 4 MiB backup elsewhere. Supply a separate 1 MiB image of the matching original code for this board. A successful build alone cannot establish compatibility.

```bash
python3 build_cfw.py original-1MiB.bin cfw-v2.bin
```

The builder refuses an existing output path. The default splash is embedded in `patch_boot_logo()`. [dis8051.py](dis8051.py) decodes banked instructions.

### Experimental and recovery tools

- [native_od.py](native_od.py) generates a **separate, unflashed** 184-byte selector for one exact v2 image. It targets two inferred initialization paths, without continuous VRR tracking. The offline tests exercise all 65,536 input words in isolation. Boot behavior remains unverified.
- [optical_probe](optical_probe/README.md) contains an independent ESP32 sketch and single-transition CSV analyzer. The sketch was compiled and the analyzer tested with synthetic data. Physical timing validation with the ESP32 is pending.
- [Hardware notes](docs/hardware.md) describe the SPI programmer and DisplayPort updater. **Both can erase flash.** A failed boot may require opening the display and recovering it with an external programmer. There is no verified independent cable-only recovery path.
