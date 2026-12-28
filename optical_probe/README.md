# Measuring this display

The [ESP32 sketch](optical_probe.ino) samples one analog light signal. The [Python analyzer](analyze.py) estimates the 10–90% transition time, peak overshoot and optional trigger-to-10% interval. Neither component measures color. The code has been compiled and tested with synthetic traces. The ESP32 timing path still needs physical validation. The separate [Android RAW probe](android/README.md) has measured relative SDR response on the reference display. The optional [Wayland service](wayland/README.md) loads the verified correction for one output.

| Goal | Equipment | What the repository currently provides |
| --- | --- | --- |
| Check variable refresh and scanout pacing | Linux DRM, compatible display | `itek-ctl watch`, `itek-scan`, `itek-pattern vrr` |
| Estimate relative SDR gray tracking | Android camera with manual RAW, PC and ADB | [Measure, export and verify](android/README.md) a 1D LUT |
| Compare gray-to-gray transitions and overshoot | ESP32, fast linear photodiode with amplifier, opaque mount | Single-transition recorder and CSV analyzer |
| Measure trigger-to-light time | Same probe plus a synchronized, isolated electrical reference | Optional trigger channel. The result includes every stage after the chosen trigger |
| Characterize strobing | Fast optical probe, repeated pulse capture and suitable timing reference | Raw samples only. Pulse width, phase and motion-picture response need separate analysis |
| Measure white, tone response, gamut and color error | Calibrated display colorimeter or spectroradiometer, appropriate spectral correction and patch software | Picture controls and visual test patterns. External color software is required |

## Timing probe

A practical first candidate is a [TI OPT101](https://www.ti.com/product/OPT101) board exposing its analog output. It combines the photodiode and transimpedance amplifier. TI specifies 14 kHz bandwidth with the internal 1 MΩ feedback resistor. This limits how short a pulse it can resolve. A separate fast photodiode and suitable amplifier are another option.

Use an opaque, soft-edged hood or stand to keep the optical geometry fixed and block room light. Avoid pressure on the LCD. The probe observes the **outside** of the panel. It needs no connection to the display electronics.

The sketch targets a classic ESP32. It reads ADC1 on GPIO34 and uses GPIO32 with an internal pull-up for an optional active-low marker. Check the module supply, common reference and analog output range against [Espressif's ADC documentation](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/adc.html). Never route a 5 V signal directly into an ESP32 input. Check dark and bright readings for noise and saturation. A separate, isolated marker is necessary for latency measurements. A serial start command alone provides no input-event timestamp.

### Capture and analyze

1. Build the sketch from the repository root with `arduino-cli compile --fqbn esp32:esp32:esp32 optical_probe`. Compiling leaves the existing SPI programmer intact. Uploading the sketch would replace it.
2. With the optical sketch running, open a serial terminal at 921600 baud. Send a lowercase `s` and capture the output from `us,adc,trigger` through `END` in a CSV file. Sampling starts immediately, independently of the trigger input.
3. Produce a **single** gray-level change inside the buffer. Leave the first and last 10% stable. A synchronized patch generator is needed for repeatable timing. The current SDL moving pattern is intended for visual checks.
4. Run `python3 optical_probe/analyze.py capture.csv`. The output uses microsecond timestamps. The sketch records 8192 samples with a minimum interval of 25 µs, so a buffer spans at least about 205 ms. Use the actual timestamps to check sampling gaps.
5. For overdrive tuning, hold a fixed mode and brightness, disable dynamic contrast and strobing, and compare several light-to-dark and dark-to-light steps. Repeat each trial. Compare response **and** overshoot, then resume with `itek-ctl od auto`.

The trigger result is meaningful only if the reference corresponds to the event being timed. A single light transition cannot establish MPRT, distinguish every source of input lag or characterize high-frequency PWM. Sensor bandwidth, ADC nonlinearity and mounting affect the result.

## Color calibration

For accurate color on Linux, borrow a supported USB display colorimeter such as an X-Rite i1Display Pro and use [ArgyllCMS](https://www.argyllcms.com/doc/instruments.html). Connect it to the PC. Select a spectral correction appropriate to the actual backlight, or obtain reference measurements with a spectroradiometer. [CCSS and CCMX](https://argyllcms.com/doc/File_Formats.html) describe two ways to correct colorimeter readings.

For an SDR starting point, save the current settings, let the panel stabilize, disable HDR, dynamic contrast, night filters and other adaptive corrections, and keep viewing geometry fixed. Aim for D65, gamma 2.2 and a luminance suited to the room, for example 120 cd/m². Measure separate validation patches after profiling and check that the compositor or application applies the correction exactly once. HDR needs its own PQ test patches, peak and black measurements, and clipping checks. An SDR ICC profile alone cannot validate HDR.

For a DIY colorimeter, an [AS73211 XYZ sensor](https://look.ams-osram.com/m/5857e141491e2d12/original/AS73211-DS000556.pdf) on a compatible I²C breakout is a candidate. It needs a separate driver, dark correction, controlled optics, reference XYZ measurements on the same display and validation on held-out patches. Absolute luminance requires a calibrated reference. This path is experimental and has no implementation in the analog probe sketch.
