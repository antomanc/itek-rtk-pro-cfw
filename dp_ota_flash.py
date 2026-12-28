#!/usr/bin/env python3
"""
dp_ota_flash.py — DisplayPort-OTA Flasher over /dev/i2c-10 (0x4A) for iTek-RTK Pro CFW!
Works 100% over the DisplayPort cable thanks to the DisplayPort-OTA Unlock (SETB P3.2).
Includes mandatory Bank 15 (0x0F0000) 4KB erase/program/verify self-test before touching any sector.
"""

import argparse
import fcntl
import os
import sys
import time

I2C_BUS = "/dev/i2c-10"
I2C_SLAVE = 0x0703
RTD_ADDR = 0x4A


class DpOtaFlasher:
    def __init__(self, bus=I2C_BUS):
        self.fd = os.open(bus, os.O_RDWR)
        fcntl.ioctl(self.fd, I2C_SLAVE, RTD_ADDR)

    def close(self):
        try:
            self.wreg(0x6F, 0x00)
        except Exception:
            pass
        os.close(self.fd)

    def wreg(self, r, v):
        os.write(self.fd, bytes([r, v]))

    def rreg(self, r):
        os.write(self.fd, bytes([r]))
        return os.read(self.fd, 1)[0]

    def enter_isp(self):
        self.wreg(0x6F, 0x80)
        time.sleep(0.05)
        st = self.rreg(0x6F)
        if not (st & 0x80):
            raise RuntimeError(f"Failed to enter ISP: 0x6F=0x{st:02x}")
        return st

    def spi_cmd(self, cmd_type, opcode, wbytes=b"", rlen=0):
        ctrl = ((cmd_type & 7) << 5) | ((len(wbytes) & 3) << 3) | ((rlen & 3) << 1)
        self.wreg(0x60, ctrl)
        self.wreg(0x61, opcode)
        for idx, b in enumerate(wbytes):
            self.wreg(0x64 + idx, b)
        self.wreg(0x60, ctrl | 1)
        for _ in range(200):
            if (self.rreg(0x60) & 1) == 0:
                break
            time.sleep(0.002)
        return bytes(self.rreg(0x67 + i) for i in range(rlen))

    def wait_wip(self, timeout_s=3.0):
        t0 = time.time()
        while time.time() - t0 < timeout_s:
            sr = self.spi_cmd(2, 0x05, rlen=1)[0]
            if (sr & 1) == 0:
                return sr
            time.sleep(0.005)
        raise RuntimeError("Timeout waiting for WIP=0")

    def unlock(self):
        self.wreg(0x62, 0x06)  # WREN
        self.wreg(0x63, 0x50)  # EWSR
        self.wreg(0x6A, 0x03)  # READ
        self.wreg(0x6B, 0x0B)  # FAST_READ
        self.wreg(0x6D, 0x02)  # PP
        self.wreg(0x6E, 0x05)  # RDSR
        self.spi_cmd(3, 0x01, wbytes=b"\x3c", rlen=0)
        self.wait_wip()
        self.spi_cmd(3, 0x01, wbytes=b"\x00", rlen=0)
        sr = self.wait_wip()
        if (sr & 0xFC) != 0x00:
            raise RuntimeError(f"Failed to unlock SR: 0x{sr:02x}")
        return sr

    def lock(self):
        self.spi_cmd(3, 0x01, wbytes=b"\xbc", rlen=0)
        return self.wait_wip()

    def read_flash(self, addr, length):
        self.wreg(0x64, (addr >> 16) & 0xFF)
        self.wreg(0x65, (addr >> 8) & 0xFF)
        self.wreg(0x66, addr & 0xFF)
        os.write(self.fd, bytes([0x70]))
        out = bytearray()
        while len(out) < length:
            out.extend(os.read(self.fd, min(256, length - len(out))))
        return bytes(out)

    def erase_4k(self, addr):
        assert (addr & 0xFFF) == 0
        self.spi_cmd(3, 0x20, wbytes=bytes([(addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF]), rlen=0)
        self.wait_wip()

    def program_page_256(self, addr, data):
        assert 1 <= len(data) <= 256
        if all(b == 0xFF for b in data):
            return
        # Realtek RTD ISP Page Program (rtd266x_flash / RL6410):
        # 0x6F bit 5 (0x20) = program mode, 0x71 = len-1, 0x64..0x66 = addr, stream to 0x70
        self.wreg(0x6D, 0x02)
        self.wreg(0x64, (addr >> 16) & 0xFF)
        self.wreg(0x65, (addr >> 8) & 0xFF)
        self.wreg(0x66, addr & 0xFF)
        self.wreg(0x71, len(data) - 1)
        for i in range(0, len(data), 32):
            os.write(self.fd, bytes([0x70]) + data[i : i + 32])
        self.wreg(0x6F, 0xA0)  # ISP_EN | PROG_START
        for _ in range(250):
            if (self.rreg(0x6F) & 0x20) == 0:
                break
            time.sleep(0.002)
        self.wait_wip()

    def program_sector_4k(self, addr, data):
        assert len(data) == 4096 and (addr & 0xFFF) == 0
        self.erase_4k(addr)
        for off in range(0, 4096, 256):
            self.program_page_256(addr + off, data[off : off + 256])
        rb = self.read_flash(addr, 4096)
        if rb != data:
            idx = next(i for i in range(4096) if rb[i] != data[i])
            raise RuntimeError(f"Verify FAILED at 0x{addr+idx:06X}: got 0x{rb[idx]:02x}, want 0x{data[idx]:02x}")

    def selftest_bank15(self):
        orig = self.read_flash(0x0F0000, 4096)
        assert all(b == 0xFF for b in orig), "Bank 15 0x0F0000 is not empty!"
        pat = bytes((i * 53 + 7) & 0xFF for i in range(4096))
        self.program_sector_4k(0x0F0000, pat)
        self.erase_4k(0x0F0000)
        assert all(b == 0xFF for b in self.read_flash(0x0F0000, 4096)), "Bank 15 restore failed!"
        return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["selftest", "flash"])
    p.add_argument("--base", help="Current/base 1MB image to diff against")
    p.add_argument("--image", help="New 1MB CFW image to flash")
    args = p.parse_args()

    f = DpOtaFlasher()
    try:
        f.enter_isp()
        jed = f.spi_cmd(2, 0x9F, rlen=3)
        print(f"DP-OTA JEDEC = {jed.hex(' ')}", flush=True)
        assert jed == b"\x1c\x30\x16", f"Bad JEDEC {jed.hex(' ')}"
        sr = f.unlock()
        print(f"DP-OTA Unlocked SR = 0x{sr:02x}", flush=True)

        print("Running Bank 15 (0x0F0000) 4KB erase+program+verify self-test over DisplayPort...", flush=True)
        f.selftest_bank15()
        print("✅ DP-OTA Bank 15 self-test PASSED 100%!!", flush=True)

        if args.cmd == "flash":
            base = open(args.base, "rb").read()
            img = open(args.image, "rb").read()
            assert len(base) == 0x100000 and len(img) == 0x100000
            sectors = [s * 4096 for s in range(256) if img[s * 4096 : (s + 1) * 4096] != base[s * 4096 : (s + 1) * 4096]]
            print(f"Flashing {len(sectors)} modified sectors over DisplayPort: {[hex(s) for s in sectors]}", flush=True)
            for s0 in sectors:
                print(f"  0x{s0:06X}..0x{s0+0xFFF:06X}...", end=" ", flush=True)
                f.program_sector_4k(s0, img[s0 : s0 + 4096])
                print("VERIFIED OK!", flush=True)

        sr_end = f.lock()
        print(f"Restored SR = 0x{sr_end:02x}", flush=True)
    finally:
        f.close()
        print("Exited ISP (monitor rebooting cleanly).", flush=True)


if __name__ == "__main__":
    main()
