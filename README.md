# iTek-RTK Pro CFW

Open-source custom firmware patcher, 8051 banked disassembler, DisplayPort-OTA flasher, ESP32 SPI flasher, and Linux control suite for the **iTek GGF 27" WQHD 240Hz** monitor (`WAM ITMF27T241QHD` — board `VP1812 Ver.1.0`, scaler **Realtek RTD2795 / RL6410**, SPI flash **EON / cFeon EN25Q32** 4 MB).

> **Note:** No copyrighted OEM firmware binaries are included in this repository. Dump your own monitor's SPI flash first and apply the clean-room patcher (`build_cfw.py`) locally.

## Features (CFW v2.0)

- **Bank 2 → Bank 11 Native 8051 Extension**: Hooks the unused default slots of `RTDDdcciSetVCPFeature` (`B02:4801`) and `RTDDdcciGetVCPFeature` (`B02:6129`) into a 30-byte Bank 2 stub (`B02:FF00`) that dispatches via Realtek's native Keil bank switcher (`0x015C`) into 43.7 KB of free code space in Bank 11 (`B11:5600+`).
- **Full Custom DDC/CI VCP Suite (`0xE0..0xEA`, `0xEF`)**:
  | VCP | Access | Function |
  |---|---|---|
  | `0xE0` | RO | CFW Version (`0x0200` = v2.0) |
  | `0xE1` | RW | Native Overdrive Gain (`0..127` → `CC80` + `1FB4` → `0x03A3`) |
  | `0xE2` | RW | Native Overdrive Enable (`0/1`; Get returns `SH=HW 03A1.7`, `SL=User CC7F.7`) |
  | `0xE3` | RO | Live Hardware Backlight PWM0 Duty (`MCU_FF4A`, 40 kHz flicker-free, max `120`) |
  | `0xE4` | RO | Live Hardware OD Gain (`0x03A3`) & Requested Brightness (`0xCC57`) |
  | `0xE5` | RW | Native 14-bit Output Gamma (`0..4`: Off / 1.8 / 2.0 / 2.2 / 2.4) |
  | `0xE6` | RW | Native Color Effect / Picture Mode (`0..5`: Standard / Game / Movie / Photo / Vivid / User) |
  | `0xE7` | RW | Native Ultra Vivid (`0..3`: Off / Low / Medium / High) |
  | `0xE8` | RW | Native DCR Dynamic Contrast (`0..1`) |
  | `0xE9` | RO | FreeSync / VRR State Telemetry (`CC79.0`) |
  | `0xEA` | RO | HDR Mode Telemetry (`CC7A`) |
  | `0xEF` | RO | Capability Bitmap (`0x07FF`) |
- **EDID Repairs (all 4 embedded EDIDs in Bank 5)**:
  - Fixes DP1/DP2 `2560x1440 @ 200Hz` DisplayID aspect ratio (`1:1` → `16:9`)
  - Normalizes DP1/DP2/HDMI1/HDMI2 physical image height to `597 × 335 mm` with valid CEA & DisplayID checksums
- **Custom 69×16 Boot Splash + Fast Boot**:
  - Replaces the stock `B00:4764..4BC3` tile map with a customizable banner and cuts the 3000 ms boot delay (`B01:BC6B`) down to 1200 ms.
- **DisplayPort-OTA Unlock**:
  - Patches `B00:E136` and `B07:8B78` (`CLR P3.2` → `SETB P3.2`) so `WP#` stays high while software block protection (`SR = 0xBC`) remains active during normal use. Future updates flash directly over the DisplayPort cable (`/dev/i2c-10`) in seconds via `dp_ota_flash.py` — no opening the monitor ever again.
- **Linux Control Suite**:
  - `itek-ctl`: CLI for Overdrive, Gamma, Picture Mode, Ultra Vivid, DCR, hidden stock RGB Black Level (`VCP 0x6C/0x6E/0x70`), and 1-click profiles (`calibrated`, `punchy`, `gaming`, `cinema`, `coding`, `vivid`, `stock`).
  - `itek-adaptive-od.py` + `itek-adaptive-od.service`: Hyprland daemon that dynamically tunes native Overdrive Gain (`0xE1`) based on active refresh rate (60 → 240 Hz).

## Quick Start

### 1. Initial Flash (one-time via ESP32-WROOM-32)
Because stock firmware holds `EN25Q32` `WP#` (`P3.2`) low with `SR = 0xBC`, the very first flash requires connecting an SPI programmer (or an **ESP32-WROOM-32** running `esp32_spi_flasher/esp32_spi_flasher.ino`) to `UM1` (`cFeon EN25Q32`, SOIC-8 on the back of `VP1812`) with the monitor **unplugged from AC mains**:

| `EN25Q32` (`UM1`) | Signal | ESP32-WROOM-32 |
|---|---|---|
| Pin 1 | `/CS` | `GPIO 5` |
| Pin 2 | `DO` (MISO) | `GPIO 19` |
| Pin 3 | `WP#` | `GPIO 21` (driven HIGH 3.3V) |
| Pin 4 | `GND` | `GND` |
| Pin 5 | `DI` (MOSI) | `GPIO 23` |
| Pin 6 | `CLK` | `GPIO 18` |
| Pin 7 | `HOLD#` | `GPIO 22` (driven HIGH 3.3V) |
| Pin 8 | `VCC` | `3V3` (**3.3V ONLY — never 5V!**) |

```bash
# 1. Verify contact & double-dump full 4 MB backup
python3 esp32_flasher.py probe
python3 esp32_flasher.py backup4m --out backup_4mb.bin

# 2. Build CFW v2.0 from your own 1 MB dump
dd if=backup_4mb.bin of=orig_1mb.bin bs=1M count=1
python3 build_cfw.py orig_1mb.bin cfw_v2.bin --logo "YOURNAME"

# 3. Flash CFW v2.0 (includes mandatory Bank 15 self-test + bit-for-bit verify)
python3 esp32_flasher.py flash-cfw --orig orig_1mb.bin --cfw cfw_v2.bin --backup backup_4mb.bin
```

### 2. All Future Updates (100% Over DisplayPort Cable!)
Once DisplayPort-OTA Unlock is installed, flash new builds directly over `/dev/i2c-*`:
```bash
python3 dp_ota_flash.py flash --bus /dev/i2c-10 --base prev_cfw.bin --image new_cfw.bin
```

### 3. Linux CLI & Adaptive Overdrive
```bash
./itek-ctl status
./itek-ctl profile calibrated
./itek-ctl od 98
./itek-ctl gamma 3
```

## Warning
Modifying monitor firmware carries a risk of bricking your display if flash contents are corrupted or mis-flashed. Always make and verify a full 4 MB hardware backup before flashing, and use at your own risk.
