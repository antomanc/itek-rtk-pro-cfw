#!/usr/bin/env python3
"""
esp32_flasher.py — Host controller for esp32_spi_flasher.ino (EN25Q32 4MB SPI Flasher).
Supports: probe, backup4m (double-read verified!), flash-cfw (Bank 15 self-test + 4 sectors + verify!).
"""

import argparse
import hashlib
import os
import sys
import termios
import time

PORT = "/dev/ttyUSB0"
BAUD = termios.B921600
ORIG_1MB = "./firmware_1mb_ORIGINAL_BACKUP.bin"
CFW_1MB = "./firmware_cfw_v1.bin"
BACKUP_4MB = "./EN25Q32_FULL_4MB_BACKUP.bin"


class ESP32Flasher:
    def __init__(self, port=PORT):
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        attrs = termios.tcgetattr(self.fd)
        # Raw 8N1 @ 921600
        attrs[0] = 0
        attrs[1] = 0
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] = 0
        attrs[4] = BAUD
        attrs[5] = BAUD
        attrs[6][termios.VMIN] = 1
        attrs[6][termios.VTIME] = 20  # 2s timeout
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        time.sleep(1.2)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def close(self):
        os.close(self.fd)

    def _read_exact(self, n):
        out = bytearray()
        while len(out) < n:
            chunk = os.read(self.fd, n - len(out))
            if not chunk:
                raise TimeoutError(f"Serial timeout reading {n} bytes (got {len(out)})")
            out.extend(chunk)
        return bytes(out)

    def ping(self):
        termios.tcflush(self.fd, termios.TCIOFLUSH)
        os.write(self.fd, b"P")
        rep = self._read_exact(3)
        assert rep == b"OK\n", f"Bad ping reply: {rep!r}"
        return True

    def jedec(self):
        os.write(self.fd, b"J")
        return self._read_exact(3)

    def rdsr(self):
        os.write(self.fd, b"S")
        return self._read_exact(1)[0]

    def wrsr(self, val):
        os.write(self.fd, bytes([ord("W"), val & 0xFF]))
        return self._read_exact(1)[0]

    def read_chunk(self, addr, length):
        assert 1 <= length <= 4096
        hdr = bytes([ord("R"), (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF, (length >> 8) & 0xFF, length & 0xFF])
        os.write(self.fd, hdr)
        raw = self._read_exact(length + 1)
        data, rx_xor = raw[:-1], raw[-1]
        calc = 0
        for b in data:
            calc ^= b
        if calc != rx_xor:
            raise RuntimeError(f"XOR mismatch reading 0x{addr:06X}: got 0x{rx_xor:02x}, calc 0x{calc:02x}")
        return data

    def read_range(self, addr, length, progress=False):
        out = bytearray()
        t0 = time.time()
        for off in range(0, length, 4096):
            n = min(4096, length - off)
            out.extend(self.read_chunk(addr + off, n))
            if progress and (off + n) % (256 * 1024) == 0:
                dt = time.time() - t0
                print(f"  Read {(off+n)//1024:4d}/{length//1024} KB ({(off+n)/dt/1024:.1f} KB/s)", flush=True)
        return bytes(out)

    def erase_4k(self, addr):
        assert (addr & 0xFFF) == 0
        os.write(self.fd, bytes([ord("E"), (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF]))
        return self._read_exact(1)[0]

    def program_page(self, addr, data):
        assert 1 <= len(data) <= 256
        if all(b == 0xFF for b in data):
            return
        x = 0
        for b in data:
            x ^= b
        hdr = bytes([ord("G"), (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF, len(data) & 0xFF])
        os.write(self.fd, hdr + data + bytes([x]))
        rep = self._read_exact(1)
        if rep != b"K":
            raise RuntimeError(f"Page program failed at 0x{addr:06X}: reply={rep!r}")

    def program_sector_4k(self, addr, data):
        assert len(data) == 4096 and (addr & 0xFFF) == 0
        self.erase_4k(addr)
        for off in range(0, 4096, 256):
            self.program_page(addr + off, data[off : off + 256])
        rb = self.read_chunk(addr, 4096)
        if rb != data:
            idx = next(i for i in range(4096) if rb[i] != data[i])
            raise RuntimeError(f"Verify FAILED at 0x{addr+idx:06X}: got 0x{rb[idx]:02x}, want 0x{data[idx]:02x}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["ping", "probe", "backup4m", "flash-cfw", "restore4m"])
    p.add_argument("--port", default=PORT)
    args = p.parse_args()

    f = ESP32Flasher(args.port)
    try:
        f.ping()
        if args.cmd == "ping":
            print("ESP32 SPI Flasher PING -> OK!")
            return

        jed = f.jedec()
        sr = f.rdsr()
        print(f"JEDEC ID: {jed.hex(' ')}  (expected: 1c 30 16) | SR = 0x{sr:02x}")
        if args.cmd == "probe":
            first16 = f.read_chunk(0, 16)
            print(f"Flash[0x00..0x0F]: {first16.hex(' ')}")
            return

        if jed != b"\x1c\x30\x16":
            raise RuntimeError(f"Wrong JEDEC ID {jed.hex(' ')}! Check wiring before proceeding!")

        if args.cmd == "backup4m":
            print("Reading FULL 4MB pass 1...")
            d1 = f.read_range(0, 0x400000, progress=True)
            print("Reading FULL 4MB pass 2 (verifying 100% deterministic contact)...")
            d2 = f.read_range(0, 0x400000, progress=True)
            if d1 != d2:
                raise RuntimeError("Pass 1 and Pass 2 DIFFER! Check SPI wiring/ground!")
            open(BACKUP_4MB, "wb").write(d1)
            print(f"✅ FULL 4MB BACKUP VERIFIED 100% IDENTICAL! Saved to {BACKUP_4MB}")
            print(f"   SHA256(4MB) = {hashlib.sha256(d1).hexdigest()}")
            print(f"   SHA256(1MB) = {hashlib.sha256(d1[:0x100000]).hexdigest()}")

        elif args.cmd == "flash-cfw":
            if not os.path.exists(BACKUP_4MB):
                raise RuntimeError("Run backup4m FIRST before flashing!")
            orig = open(ORIG_1MB, "rb").read()
            cfw = open(CFW_1MB, "rb").read()
            target_sectors = [s * 4096 for s in range(len(cfw) // 4096) if cfw[s * 4096 : (s + 1) * 4096] != orig[s * 4096 : (s + 1) * 4096]]

            # 1. Unlock SR (two-step 0x3C -> 0x00 in case SRP=1)
            print(f"Unlocking SR (initial=0x{sr:02x})...")
            sr = f.wrsr(0x3C)
            sr = f.wrsr(0x00)
            print(f"SR after unlock = 0x{sr:02x}")
            if (sr & 0xFC) != 0x00:
                raise RuntimeError(f"Failed to clear SR! Got 0x{sr:02x} — check WP# (GPIO 21 -> Pin 3)!")

            # 2. Safety self-test on free Bank 15 (0x0F0000)
            print("Running Bank 15 (0x0F0000) 4KB erase+program+verify self-test...")
            assert all(b == 0xFF for b in f.read_chunk(0x0F0000, 4096)), "Bank 15 not empty!"
            test_sec = bytes((i * 37 + 13) & 0xFF for i in range(4096))
            f.program_sector_4k(0x0F0000, test_sec)
            f.erase_4k(0x0F0000)
            assert all(b == 0xFF for b in f.read_chunk(0x0F0000, 4096)), "Bank 15 restore to 0xFF failed!"
            print("✅ Bank 15 4KB self-test PASSED 100%!")

            # 3. Flash ONLY the 4 modified CFW sectors!
            print(f"Flashing {len(target_sectors)} CFW v1.0 sectors: {[hex(s) for s in target_sectors]}")
            for s0 in target_sectors:
                print(f"  0x{s0:06X}..0x{s0+0xFFF:06X}...", end=" ", flush=True)
                f.program_sector_4k(s0, cfw[s0 : s0 + 4096])
                print("VERIFIED OK!", flush=True)

            # 4. Restore original SR=0xBC
            sr_end = f.wrsr(0xBC)
            print(f"Restored flash protection SR = 0x{sr_end:02x}")
            print("\n🚀🎉🔥 iTek-RTK Pro CFW v1.0 FLASHED & VERIFIED BIT-FOR-BIT!!")

        elif args.cmd == "restore4m":
            b4 = open(BACKUP_4MB, "rb").read()
            assert len(b4) == 0x400000
            f.wrsr(0x3C)
            sr = f.wrsr(0x00)
            assert (sr & 0xFC) == 0x00, f"Cannot unlock SR=0x{sr:02x}"
            for s0 in range(0, 0x100000, 4096):
                cur = f.read_chunk(s0, 4096)
                if cur != b4[s0 : s0 + 4096]:
                    print(f"  Restoring sector 0x{s0:06X}...", end=" ", flush=True)
                    f.program_sector_4k(s0, b4[s0 : s0 + 4096])
                    print("OK!", flush=True)
            f.wrsr(0xBC)
            print("✅ Original firmware restored & verified!")
    finally:
        f.close()


if __name__ == "__main__":
    main()
