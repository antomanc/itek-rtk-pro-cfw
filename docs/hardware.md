# Hardware and recovery notes

The original experiment used an ESP32-WROOM-32 with the EON EN25Q32 on a VP1812 Ver. 1.0 board. These notes record the setup for that board. Verify the chip, voltage, pin orientation and isolation independently before any hardware work. An unplugged display can retain hazardous voltages. In-circuit programming may back-power the board. Leave internal work to someone qualified to handle it.

## SPI programmer reference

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

The [SPI sketch](../esp32_spi_flasher/esp32_spi_flasher.ino) and the [optical sketch](../optical_probe/optical_probe.ino) serve different purposes. Uploading one replaces the other on a single ESP32.

The legacy [ESP32 host tool](../esp32_flasher.py) defaults to `/dev/ttyUSB0` and accepts `--port`. Its backup command compares two full reads and writes `EN25Q32_FULL_4MB_BACKUP.bin` in the current directory. Preserve earlier copies elsewhere. Its write path expects the **v1** filename and specific original image. It is not a general v2 installer.

## DisplayPort update limits

The v2 patch changes the startup handling of the write-protect pin at `B00:E136` and `B07:8B78`. [dp_ota_flash.py](../dp_ota_flash.py) assumes a working DisplayPort programming path and a hard-coded adapter. The Linux CLI's automatic panel detection and lock do not extend to either flasher.

The updater compares files supplied by the operator to decide which sectors to write. It does not establish that the current chip matches the supplied baseline. Even its self-test erases and programs a sector. Do not use it as a read-only probe. An interruption can leave protection settings changed or the display unable to boot. Keep a verified external recovery option.
