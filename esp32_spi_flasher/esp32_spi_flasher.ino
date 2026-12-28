/*
 * esp32_spi_flasher.ino — Rock-solid USB-Serial SPI NOR Flasher for EN25Q32 (4MB)
 * Target: ESP32-WROOM-32 (esp32:esp32:esp32)
 *
 * Pinout (all 1-to-1, no Y-splices needed!):
 *   EN25Q32 Pin 1 (/CS)   -> GPIO 5
 *   EN25Q32 Pin 2 (DO)    -> GPIO 19 (MISO)
 *   EN25Q32 Pin 3 (WP#)   -> GPIO 21 (OUTPUT HIGH = 3.3V)
 *   EN25Q32 Pin 4 (GND)   -> GND
 *   EN25Q32 Pin 5 (DI)    -> GPIO 23 (MOSI)
 *   EN25Q32 Pin 6 (CLK)   -> GPIO 18 (SCK)
 *   EN25Q32 Pin 7 (HOLD#) -> GPIO 22 (OUTPUT HIGH = 3.3V)
 *   EN25Q32 Pin 8 (VCC)   -> 3V3
 *
 * Simple binary protocol @ 921600 baud (8N1):
 *   'P' -> replies "OK\n" (ping)
 *   'J' -> replies 3 bytes JEDEC ID (0x9F)
 *   'S' -> replies 1 byte RDSR (0x05)
 *   'W' <sr> -> WREN (0x06) + WRSR (0x01 <sr>) + wait WIP=0 -> replies 1 byte new RDSR
 *   'R' <a2><a1><a0><len_hi><len_lo> -> READ (0x03) len bytes (1..4096) -> replies <len> bytes + 1 byte XOR checksum
 *   'E' <a2><a1><a0> -> WREN (0x06) + 4KB Sector Erase (0x20) + wait WIP=0 -> replies 1 byte RDSR
 *   'G' <a2><a1><a0><len_lo(0=256)><data...><xor> -> verify xor, WREN (0x06) + Page Program (0x02) + wait WIP=0 -> replies 'K' or 'X'
 */

#include <SPI.h>

static const int PIN_CS   = 5;
static const int PIN_CLK  = 18;
static const int PIN_MISO = 19;
static const int PIN_MOSI = 23;
static const int PIN_WP   = 21;
static const int PIN_HOLD = 22;

static SPISettings spiCfg(2000000, MSBFIRST, SPI_MODE0); // 2 MHz: super clean & fast!

static uint8_t readExact() {
  while (!Serial.available()) {
    delayMicroseconds(50);
  }
  return (uint8_t)Serial.read();
}

static void readBytesExact(uint8_t *buf, size_t n) {
  size_t got = 0;
  while (got < n) {
    int avail = Serial.available();
    if (avail > 0) {
      size_t take = min((size_t)avail, n - got);
      got += Serial.readBytes((char *)(buf + got), take);
    } else {
      delayMicroseconds(50);
    }
  }
}

static uint8_t spiRDSR() {
  SPI.beginTransaction(spiCfg);
  digitalWrite(PIN_CS, LOW);
  SPI.transfer(0x05);
  uint8_t sr = SPI.transfer(0x00);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();
  return sr;
}

static void spiWREN() {
  SPI.beginTransaction(spiCfg);
  digitalWrite(PIN_CS, LOW);
  SPI.transfer(0x06);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();
}

static uint8_t waitWIP(uint32_t timeoutMs = 5000) {
  uint32_t t0 = millis();
  while (millis() - t0 < timeoutMs) {
    uint8_t sr = spiRDSR();
    if ((sr & 0x01) == 0) return sr;
    delay(1);
  }
  return spiRDSR();
}

static uint8_t pageBuf[4096];

void setup() {
  Serial.begin(921600);
  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);

  // Pull WP# and HOLD# firmly HIGH (3.3V)
  pinMode(PIN_WP, OUTPUT);
  digitalWrite(PIN_WP, HIGH);
  pinMode(PIN_HOLD, OUTPUT);
  digitalWrite(PIN_HOLD, HIGH);

  SPI.begin(PIN_CLK, PIN_MISO, PIN_MOSI, PIN_CS);
}

void loop() {
  if (!Serial.available()) return;
  uint8_t cmd = (uint8_t)Serial.read();

  if (cmd == 'P') {
    Serial.print("OK\n");
  } else if (cmd == 'J') {
    uint8_t id[3];
    SPI.beginTransaction(spiCfg);
    digitalWrite(PIN_CS, LOW);
    SPI.transfer(0x9F);
    id[0] = SPI.transfer(0x00);
    id[1] = SPI.transfer(0x00);
    id[2] = SPI.transfer(0x00);
    digitalWrite(PIN_CS, HIGH);
    SPI.endTransaction();
    Serial.write(id, 3);
  } else if (cmd == 'S') {
    uint8_t sr = spiRDSR();
    Serial.write(&sr, 1);
  } else if (cmd == 'W') {
    uint8_t val = readExact();
    spiWREN();
    SPI.beginTransaction(spiCfg);
    digitalWrite(PIN_CS, LOW);
    SPI.transfer(0x01);
    SPI.transfer(val);
    digitalWrite(PIN_CS, HIGH);
    SPI.endTransaction();
    uint8_t sr = waitWIP();
    Serial.write(&sr, 1);
  } else if (cmd == 'R') {
    uint8_t hdr[5];
    readBytesExact(hdr, 5);
    uint16_t len = ((uint16_t)hdr[3] << 8) | hdr[4];
    if (len == 0 || len > 4096) len = 4096;
    SPI.beginTransaction(spiCfg);
    digitalWrite(PIN_CS, LOW);
    SPI.transfer(0x03);
    SPI.transfer(hdr[0]);
    SPI.transfer(hdr[1]);
    SPI.transfer(hdr[2]);
    uint8_t x = 0;
    for (uint16_t i = 0; i < len; i++) {
      uint8_t b = SPI.transfer(0x00);
      pageBuf[i] = b;
      x ^= b;
    }
    digitalWrite(PIN_CS, HIGH);
    SPI.endTransaction();
    Serial.write(pageBuf, len);
    Serial.write(&x, 1);
  } else if (cmd == 'E') {
    uint8_t adr[3];
    readBytesExact(adr, 3);
    spiWREN();
    SPI.beginTransaction(spiCfg);
    digitalWrite(PIN_CS, LOW);
    SPI.transfer(0x20);
    SPI.transfer(adr[0]);
    SPI.transfer(adr[1]);
    SPI.transfer(adr[2]);
    digitalWrite(PIN_CS, HIGH);
    SPI.endTransaction();
    uint8_t sr = waitWIP();
    Serial.write(&sr, 1);
  } else if (cmd == 'G') {
    uint8_t hdr[4];
    readBytesExact(hdr, 4);
    uint16_t len = hdr[3] == 0 ? 256 : hdr[3];
    readBytesExact(pageBuf, len);
    uint8_t rx_xor = readExact();
    uint8_t calc = 0;
    for (uint16_t i = 0; i < len; i++) calc ^= pageBuf[i];
    if (calc != rx_xor) {
      Serial.write('X');
      return;
    }
    spiWREN();
    SPI.beginTransaction(spiCfg);
    digitalWrite(PIN_CS, LOW);
    SPI.transfer(0x02);
    SPI.transfer(hdr[0]);
    SPI.transfer(hdr[1]);
    SPI.transfer(hdr[2]);
    for (uint16_t i = 0; i < len; i++) {
      SPI.transfer(pageBuf[i]);
    }
    digitalWrite(PIN_CS, HIGH);
    SPI.endTransaction();
    waitWIP();
    Serial.write('K');
  }
}
