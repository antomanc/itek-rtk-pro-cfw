# Display experiments

Use the existing phone and PC first. Record the panel mode, measured refresh, brightness, camera settings and repeated trials. Keep the SDR curve fixed for comparisons. Preserve the starting settings and restore them after each run.

- [ ] **Ghosting at lower refresh rates & FreeSync.** Repeat the 240 Hz moving-stripe overdrive sweep at 60, 120 and 144 Hz (and under active FreeSync) to validate the full adaptive overdrive curve.
- [ ] **Panel uniformity.** Sample a 3 × 3 grid on white and mid-gray with fixed exposure, distance and angle. Move the phone parallel to the panel so each patch uses the same central sensor crop. Repeat the center between rows to estimate drift. Report relative variation and repeatability.

## Completed on the reference setup

- [x] Measure relative SDR gray tracking with Android RAW, verify a half-strength LUT, and refine globally to median gamma 2.21 (R 2.208 / G 2.208 / B 2.231, mean RGB spread 0.89%).
- [x] Apply the LUT to the enrolled output through Wayland and compare all 4096 DRM entries per channel.
- [x] Verify removal on HDR playback, automatic restoration on SDR and an unchanged secondary display.
- [x] Characterize HDR10 PQ tone mapping (`on`, `limited`, `off`) with `hdr_probe.py`; enable and verify `tonemap = "limited"` on fullscreen `DP-2` (+59% peak brightness vs `on`, no clipping through 1000 nit).
- [x] Check backlight flicker/PWM at 20%, 50% and 100% OSD brightness (200–1000 µs shutter): flicker-free within rolling-shutter bandwidth (row RMS 0.38–0.52%, max FFT peak ≤ 0.13%).
- [x] Characterize 240 Hz overdrive response (OD 50–127) with moving 64↔192 stripes: mapped overshoot knee at 90–98 (auto = 98, 8.6% peak overshoot; 106 jumps to 14.2%, 127 hits 46.3%).
