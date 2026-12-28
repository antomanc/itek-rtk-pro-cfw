#!/usr/bin/env python3
"""
itek-adaptive-od.py — Refresh-Rate Adaptive Overdrive Daemon for Hyprland + iTek-RTK Pro CFW v2.0.
Watches the active refresh rate on DP-2 and automatically tunes native Overdrive Gain (VCP 0xE1)
to eliminate inverse ghosting at low Hz while keeping razor-sharp response at 240 Hz.
"""

import fcntl
import json
import os
import subprocess
import time

I2C_BUS = "/dev/i2c-10"
I2C_SLAVE = 0x0703
DDC_ADDR = 0x37


def set_vcp(vcp, value):
    fd = os.open(I2C_BUS, os.O_RDWR)
    try:
        fcntl.ioctl(fd, I2C_SLAVE, DDC_ADDR)
        pkt = [0x51, 0x84, 0x03, vcp & 0xFF, (value >> 8) & 0xFF, value & 0xFF]
        chk = 0x6E
        for b in pkt:
            chk ^= b
        pkt.append(chk)
        os.write(fd, bytes(pkt))
        time.sleep(0.06)
    finally:
        os.close(fd)


def gain_for_hz(hz):
    if hz < 75:
        return 35   # 60Hz: gentle OD, zero inverse ghosting
    elif hz < 130:
        return 55   # 120Hz: balanced
    elif hz < 155:
        return 68   # 144Hz: crisp
    elif hz < 185:
        return 78   # 165Hz: fast
    elif hz < 220:
        return 88   # 200Hz: aggressive
    else:
        return 98   # 240Hz: maximum speed without overshoot


def get_dp2_hz():
    out = subprocess.check_output(["hyprctl", "monitors", "-j"], text=True)
    for m in json.loads(out):
        if m.get("name") == "DP-2":
            return float(m.get("refreshRate", 0.0))
    return 0.0


def main():
    last_gain = None
    print("itek-adaptive-od daemon started (watching DP-2 refresh rate)...", flush=True)
    while True:
        try:
            hz = get_dp2_hz()
            if hz > 0:
                target = gain_for_hz(hz)
                if target != last_gain:
                    set_vcp(0xE5, 3)  # Keep calibrated 14-bit Gamma 2.2 active across mode switches!
                    set_vcp(0xE2, 1)
                    set_vcp(0xE1, target)
                    print(f"DP-2 @ {hz:.1f}Hz -> Adaptive OD Gain = {target}/127 + Gamma 2.2", flush=True)
                    last_gain = target
        except Exception as e:
            print(f"Warn: {e}", flush=True)
        time.sleep(2.0)


if __name__ == "__main__":
    main()
