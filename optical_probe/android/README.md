# iTek RAW for Android

This experimental tool measures the **relative SDR tone response** of a QHD display using the main Android camera. The phone needs a Bayer RAW_SENSOR stream, manual exposure and Camera2 camera ID 0. No root required. The PC must have SDL2, libdrm, NumPy, Python 3 and an authorized ADB connection to one phone. The tool makes no monitor writes.

## Build locally

Use JDK 21, the Android SDK, zip, a C compiler and sdl2-config. The build script defaults to Android platform android-37.0 and build tools 36.0.0. Override ANDROID_HOME, PLATFORM and BUILD_TOOLS if needed. Run from this directory.

```sh
./build.sh
cc -Wall -O2 patches.c -o build/patches $(sdl2-config --cflags --libs)
python3 -m unittest -v test_measure
adb install build/probe.apk
```

This is a local debug build. The signing key stays under the user's state directory. ADB uses run-as to access a private command file and one numeric response. Only use a trusted computer. Disable wireless debugging after the session. To remove the app run `adb uninstall org.itek.rawprobe`.

## Capture

1. Use SDR and native resolution with exactly one 2560×1440 output. Warm up the display. Switch off dynamic contrast, night filters, strobing and adaptive adjustments. Keep room lighting steady and dim. Avoid reflections.
2. Run `python3 measure.py --wait 120` on the PC. Aim the phone's main rear lens straight at screen center from around 20 cm away. Use a stable support. Keep the camera off the panel.
3. Open iTek RAW, tap **Avvia sonda** and grant camera access while using the app. Keep it in the foreground. The PC presents a white patch and selects an exposure. Hold still for the entire gray and primary sequence. Escape closes the pattern window. **Ferma** or leaving the app closes the camera.
4. Inspect the JSON under `$XDG_STATE_HOME/itek/raw` (default `~/.local/state/itek/raw`). Repeat before comparing picture presets. Discard inconsistent runs.

## Interpretation

The phone reduces a 256×256 central crop to three Bayer channel means, corrects the sensor black level, and discards the frame. It has no Internet permission and writes no photos. Three samples per patch provide a median. The PC checks exposure and timestamp consistency, clipping, repeatability, black and white drift, and approximate primary additivity. Thresholds are experimental.

The measured black-subtracted red, green and blue vectors form a basis in camera space. Solving in that basis and normalizing to the panel's own white gives relative primary intensities. Gamma is a log-domain power fit over code values 64–208. This assumes a linear sensor and stable, additive display primaries. It includes the compositor and any active color transforms. It cannot provide absolute luminance, D65, gamut, Delta E, an ICC profile or pixel timing. A neutral-looking result relative to the measured white can still have a tinted white point.

## Optional SDR correction

`python3 measure.py --export REPORT.json` creates a 256-entry, per-channel 1D .cube alongside an uncorrected session. It inverts the measured relative response toward a 2.2 power law, mixes in half the correction and tapers back to identity at black and white. It preserves the display's existing white point. Use only under the same SDR settings. Export only writes the file. The optional [Wayland service](../wayland/README.md) can apply it to the whole SDR output after verification.

For a new physical pass use `python3 measure.py --verify REPORT.cube --wait 120` and start the phone again. This applies the table only to the temporary test patches at 8-bit precision. Compare the new JSON with the original, in particular the channel spread on neutral grays. Do not stack corrections or extrapolate to HDR.

Stop any global correction before baseline capture or patch-only verification. With the Wayland service already active, use `python3 measure.py --global-test --wait 120` to measure the current desktop path. This mode requires an active DRM gamma table and prevents exporting a second correction from that report.

## HDR PQ and line-profile scan mode

- `python3 hdr_probe.py` generates a lossless 10-bit PQ / BT.2020 HEVC patch sequence (0 to 1000 nit plus BT.709 primaries in BT.2020), plays it fullscreen in `mpv`, verifies DRM HDR10 metadata and inactive SDR `GAMMA_LUT`, and records relative PQ levels.
- `Probe.java` also supports a `scan` request (`measure.shot(exposure_ns, scan=True)`), which collapses the central 1024×1024 Bayer green channel into two 512-point 1D profiles (rows and columns) plus `SENSOR_ROLLING_SHUTTER_SKEW`, allowing flicker/PWM checks and moving-edge overdrive overshoot scans without transferring image frames.
