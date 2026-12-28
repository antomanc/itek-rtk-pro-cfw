# Display experiments

Use the existing phone and PC first. Record the panel mode, measured refresh, brightness, camera settings and repeated trials. Keep the SDR curve fixed for comparisons. Preserve the starting settings and restore them after each run.

- [ ] **Ghosting at different refresh rates.** Record the same moving dark and bright edges at 60, 120, 144 and 240 Hz with `itek-pattern motion`. Check actual capture timestamps and compare repeated clips at matched shutter and speed. Separate camera blur and rolling shutter from persistent trails. At 240 fps, frames are about 4.17 ms apart.
- [ ] **Overdrive tuning.** Compare automatic gain against small positive and negative trims at fixed refresh, then repeat under FreeSync. Score dark trails and bright inverse ghosting separately. Keep the current curve until repeated trials favor a change. Restore the original trim and OD policy.
- [ ] **Flicker and strobing.** Compare uniform fields at several brightness levels, with MPRT off and on where supported. Vary shutter time and capture rate to check for aliasing. Record visible bands as observations. A clean clip cannot rule out high-frequency PWM.
- [ ] **Panel uniformity.** Sample a 3 × 3 grid on white and mid-gray with fixed exposure, distance and angle. Move the phone parallel to the panel so each patch uses the same central sensor crop. Repeat the center between rows to estimate drift. Report relative variation and repeatability.

## Completed on the reference setup

- [x] Measure relative SDR gray tracking with Android RAW and verify a half-strength LUT on a second patch sequence.
- [x] Apply the LUT to the enrolled output through Wayland and compare all 4096 DRM entries per channel.
- [x] Verify removal on HDR playback, automatic restoration on SDR and an unchanged secondary display.
