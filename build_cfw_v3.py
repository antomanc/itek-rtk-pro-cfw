#!/usr/bin/env python3
"""
build_cfw_v3.py — Build iTek-RTK Pro CFW v3.0 for Realtek RTD2795 (RL6410).

New in v3.0 (on top of v2.0):
  - Native 8051 Adaptive Overdrive selector in Bank 4 (0x4F2EA -> 0x4FF00, 184 bytes,
    exhaustively verified over all 65,536 counter states): automatic OD gain on any OS/console/BIOS.
  - VCP 0xE3 RW: Direct Zero-Wear Hardware PWM0 Backlight Control (0..120 -> MCU_FF4A),
    enabling instant Midnight Ultra-Dim and smooth animated fades with zero SPI NVRAM wear.
  - DP1/DP2 EDID Upgrades:
      * Extended FreeSync / VRR range: 40–240 Hz (was 48–240 Hz)
      * Accurate HDR Static Metadata: Max 308 nit / Min 0.30 nit (was fake 409 nit / 0.18 nit)
  - CFW Version 0x0300, Capability Bitmap 0x0FFF.
  - Preserves Omarchy 69x16 Boot Logo, 1200ms fast boot, DP-OTA + HDMI-ISP unlock (SETB P3.2).
"""

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path("/home/antomanc/.t3/scratch/2026-12-28-allora-ho-visto-letto-notizie-9f7bf0aa")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "itek-rtk-pro-cfw"))

from dis8051 import disasm_bank
import build_cfw_v2 as v2
import native_od

SRC = ROOT / "firmware_1mb_ORIGINAL_BACKUP.bin"
V2_BIN = ROOT / "firmware_cfw_v2.bin"
DST = ROOT / "firmware_cfw_v3.bin"


def build_bank11_v3():
    """CFW v3.0 Bank 11 extension @ 0x5600: adds VCP 0xE3 RW (MCU_FF4A), ver 0x0300, caps 0x0FFF."""
    a = v2.Asm8051(0x5600)

    a.label("entry_set")
    a.ljmp("b11_set")
    a.label("entry_get")
    a.ljmp("b11_get")

    # Helper: calc_region_dptr(base_lo in R6)
    a.label("calc_region_dptr")
    a.emit(0xC0, 0x06)
    a.lcall(0x1B58)
    a.emit(0xAD, 0x07)
    a.mov_dptr(0xCC6F)
    a.movx_a_dptr()
    a.emit(0xFF)
    a.lcall(0x1B28)
    a.emit(0xEF)
    a.emit(0x75, 0xF0, 0x19)
    a.emit(0xA4)
    a.emit(0xD0, 0x06)
    a.emit(0x2E)
    a.emit(0xF5, 0x82)
    a.emit(0xE5, 0xF0)
    a.emit(0x34, 0xCC)
    a.emit(0xF5, 0x83)
    a.ret()

    # Helper: read_clamped_sl(max in R5) -> A
    a.label("read_clamped_sl")
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.emit(0xFF)
    a.clr_c()
    a.emit(0xED)
    a.emit(0x9F)
    a.jc("clamp_use_max")
    a.emit(0xEF)
    a.ret()
    a.label("clamp_use_max")
    a.emit(0xED)
    a.ret()

    # ================= SET VCP =================
    a.label("b11_set")
    a.mov_dptr(0xCB69)
    a.movx_a_dptr()

    # 0xE1: Native Overdrive Gain (0..127)
    a.cjne_a_imm(0xE1, "set_e2")
    a.mov_rn_imm(5, 0x7F)
    a.lcall("read_clamped_sl")
    a.mov_dptr(0xCC80)
    a.movx_dptr_a()
    a.lcall(0x1FB4)
    a.ljmp("set_ok")

    # 0xE2: Native Overdrive Enable (0..1)
    a.label("set_e2")
    a.cjne_a_imm(0xE2, "set_e3")
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.mov_dptr(0xCC7F)
    a.jz("set_e2_off")
    a.movx_a_dptr()
    a.emit(0x44, 0x80)
    a.sjmp("set_e2_wr")
    a.label("set_e2_off")
    a.movx_a_dptr()
    a.emit(0x54, 0x7F)
    a.label("set_e2_wr")
    a.movx_dptr_a()
    a.lcall(0x1FB4)
    a.ljmp("set_ok")

    # 0xE3: Direct Hardware PWM0 Backlight Duty (0..120 -> MCU_FF4A, zero NVRAM wear!)
    a.label("set_e3")
    a.cjne_a_imm(0xE3, "set_e5")
    a.mov_rn_imm(5, 0x78)  # max 120
    a.lcall("read_clamped_sl")
    a.mov_dptr(0xFF4A)
    a.movx_dptr_a()
    a.ljmp("set_ok")

    # 0xE5: Native 14-bit Gamma Preset (0..4)
    a.label("set_e5")
    a.cjne_a_imm(0xE5, "set_e6")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.emit(0xC0, 0x82)
    a.emit(0xC0, 0x83)
    a.mov_rn_imm(5, 0x04)
    a.lcall("read_clamped_sl")
    a.emit(0xFE)
    a.emit(0xD0, 0x83)
    a.emit(0xD0, 0x82)
    a.movx_a_dptr()
    a.emit(0x54, 0xF8)
    a.emit(0x4E)
    a.movx_dptr_a()
    a.lcall(0x1B58)
    a.lcall(0x1B5E)
    a.lcall(0x1F12)
    a.ljmp("set_ok")

    # 0xE6: Native Color Effect / Picture Mode (0..5)
    a.label("set_e6")
    a.cjne_a_imm(0xE6, "set_e7")
    a.mov_rn_imm(6, 0x17)
    a.lcall("calc_region_dptr")
    a.emit(0xC0, 0x82)
    a.emit(0xC0, 0x83)
    a.mov_rn_imm(5, 0x05)
    a.lcall("read_clamped_sl")
    a.emit(0xFE)
    a.emit(0xD0, 0x83)
    a.emit(0xD0, 0x82)
    a.movx_a_dptr()
    a.emit(0x54, 0xF0)
    a.emit(0x4E)
    a.movx_dptr_a()
    a.lcall(0x1B58)
    a.lcall(0x1B5E)
    a.lcall(0x1BB2)
    a.ljmp("set_ok")

    # 0xE7: Native Ultra Vivid (0..3)
    a.label("set_e7")
    a.cjne_a_imm(0xE7, "set_e8")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.emit(0xC0, 0x82)
    a.emit(0xC0, 0x83)
    a.mov_rn_imm(5, 0x03)
    a.lcall("read_clamped_sl")
    a.emit(0x03)
    a.emit(0x03)
    a.emit(0x54, 0xC0)
    a.emit(0xFE)
    a.emit(0xD0, 0x83)
    a.emit(0xD0, 0x82)
    a.movx_a_dptr()
    a.emit(0x54, 0x3F)
    a.emit(0x4E)
    a.movx_dptr_a()
    a.lcall(0x1B58)
    a.lcall(0x1B5E)
    a.lcall(0x1BA0)
    a.ljmp("set_ok")

    # 0xE8: Native DCR (0..1)
    a.label("set_e8")
    a.cjne_a_imm(0xE8, "set_unsup")
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.jz("set_e8_off")
    a.emit(0xD2, 0x00)
    a.lcall(0x1F30)
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x44, 0x40)
    a.movx_dptr_a()
    a.ljmp("set_ok")
    a.label("set_e8_off")
    a.emit(0xC2, 0x00)
    a.lcall(0x1F30)
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x54, 0xBF)
    a.movx_dptr_a()

    a.label("set_ok")
    a.mov_rn_imm(7, 0x01)
    a.ret()

    a.label("set_unsup")
    a.mov_rn_imm(7, 0x00)
    a.ret()

    # ================= GET VCP =================
    a.label("b11_get")
    a.mov_dptr(0xCB69)
    a.movx_a_dptr()

    # 0xE0: CFW Version = 0x0300 (v3.0)
    a.cjne_a_imm(0xE0, "get_e1")
    a.mov_rn_imm(2, 0x03)
    a.mov_rn_imm(3, 0x00)
    a.ljmp("get_max_ffff")

    # 0xE1: Native OD Gain
    a.label("get_e1")
    a.cjne_a_imm(0xE1, "get_e2")
    a.mov_dptr(0xCC80)
    a.mov_rn_imm(5, 0x7F)
    a.ljmp("get_byte_dptr")

    # 0xE2: OD Status
    a.label("get_e2")
    a.cjne_a_imm(0xE2, "get_e3")
    a.mov_dptr(0x03A1)
    a.movx_a_dptr()
    a.emit(0x23)
    a.emit(0x54, 0x01)
    a.emit(0xFA)
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x23)
    a.emit(0x54, 0x01)
    a.emit(0xFB)
    a.mov_rn_imm(4, 0x01)
    a.mov_rn_imm(5, 0x01)
    a.ljmp("get_ok")

    # 0xE3: Live HW PWM0 Duty (MCU_FF4A, max 120)
    a.label("get_e3")
    a.cjne_a_imm(0xE3, "get_e4")
    a.mov_dptr(0xFF4A)
    a.mov_rn_imm(5, 0x78)
    a.ljmp("get_byte_dptr")

    # 0xE4: Live HW OD Gain (03A3) | Requested Brightness (CC57)
    a.label("get_e4")
    a.cjne_a_imm(0xE4, "get_e5")
    a.mov_dptr(0x03A3)
    a.movx_a_dptr()
    a.emit(0xFA)
    a.mov_dptr(0xCC57)
    a.movx_a_dptr()
    a.emit(0xFB)
    a.mov_rn_imm(4, 0x7F)
    a.mov_rn_imm(5, 0x64)
    a.ljmp("get_ok")

    # 0xE5: Native Gamma Preset
    a.label("get_e5")
    a.cjne_a_imm(0xE5, "get_e6")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.movx_a_dptr()
    a.emit(0x54, 0x07)
    a.mov_rn_imm(5, 0x04)
    a.ljmp("get_val_a")

    # 0xE6: Native Color Effect
    a.label("get_e6")
    a.cjne_a_imm(0xE6, "get_e7")
    a.mov_rn_imm(6, 0x17)
    a.lcall("calc_region_dptr")
    a.movx_a_dptr()
    a.emit(0x54, 0x0F)
    a.mov_rn_imm(5, 0x05)
    a.ljmp("get_val_a")

    # 0xE7: Native Ultra Vivid
    a.label("get_e7")
    a.cjne_a_imm(0xE7, "get_e8")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.movx_a_dptr()
    a.emit(0x23)
    a.emit(0x23)
    a.emit(0x54, 0x03)
    a.mov_rn_imm(5, 0x03)
    a.ljmp("get_val_a")

    # 0xE8: Native DCR
    a.label("get_e8")
    a.cjne_a_imm(0xE8, "get_e9")
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x23)
    a.emit(0x23)
    a.emit(0x54, 0x01)
    a.mov_rn_imm(5, 0x01)
    a.sjmp("get_val_a")

    # 0xE9: FreeSync Telemetry
    a.label("get_e9")
    a.cjne_a_imm(0xE9, "get_ea")
    a.mov_dptr(0xCC79)
    a.movx_a_dptr()
    a.emit(0x54, 0x01)
    a.mov_rn_imm(5, 0x01)
    a.sjmp("get_val_a")

    # 0xEA: HDR Telemetry
    a.label("get_ea")
    a.cjne_a_imm(0xEA, "get_ef")
    a.mov_dptr(0xCC7A)
    a.mov_rn_imm(5, 0xFF)
    a.sjmp("get_byte_dptr")

    # 0xEF: Capability Bitmap = 0x0FFF (v3.0: includes 0xE3 RW PWM0)
    a.label("get_ef")
    a.cjne_a_imm(0xEF, "get_unsup")
    a.mov_rn_imm(2, 0x0F)
    a.mov_rn_imm(3, 0xFF)

    a.label("get_max_ffff")
    a.mov_rn_imm(4, 0xFF)
    a.mov_rn_imm(5, 0xFF)
    a.sjmp("get_ok")

    a.label("get_byte_dptr")
    a.movx_a_dptr()
    a.label("get_val_a")
    a.emit(0xFB)
    a.mov_rn_imm(2, 0x00)
    a.mov_rn_imm(4, 0x00)

    a.label("get_ok")
    a.mov_rn_imm(6, 0x01)
    a.ret()

    a.label("get_unsup")
    a.mov_rn_imm(6, 0x00)
    a.ret()

    code = a.assemble()
    return code, a.labels["entry_set"], a.labels["entry_get"]


def patch_edids_v3(fw):
    # Apply v2 EDID fixes first
    v2.patch_edids(fw)
    # Upgrade DP1 and DP2 EDIDs:
    # 1. FreeSync min V-rate: 48 Hz (0x30) -> 40 Hz (0x28) at base + 0x71
    # 2. HDR Static Metadata: Max 409 nit (0x61) -> 308 nit (0x54), Min 0.18 nit (0x3D) -> 0.30 nit (0x50)
    for base in (0x053ADE, 0x053C5E):
        assert fw[base + 0x6C : base + 0x73] == bytes.fromhex("00 00 00 fd 00 30 f0")
        fw[base + 0x71] = 0x28  # 40 Hz min FreeSync
        v2.fix_edid_checksum(fw, base + 0x00)

        assert fw[base + 0x9D : base + 0xA4] == bytes.fromhex("e6 06 05 01 61 61 3d")
        fw[base + 0xA1] = 0x54  # Max luminance = 308.4 nit
        fw[base + 0xA2] = 0x54  # Max frame-average = 308.4 nit
        fw[base + 0xA3] = 0x50  # Min luminance = 0.304 nit (1000:1)

        # AMD FreeSync2 VSDB at base + 0xA4: sync 40-240 Hz & 308/0.30 nit
        assert fw[base + 0xA4 : base + 0xB2] == bytes.fromhex("6d 1a 00 00 02 17 30 f0 00 0f 62 3c 62 3c")
        fw[base + 0xAA] = 0x28  # 40 Hz min FreeSync2
        fw[base + 0xAE] = 0x54  # Max luminance = 308.4 nit
        fw[base + 0xAF] = 0x50  # Min luminance = 0.304 nit
        fw[base + 0xB0] = 0x54  # Max luminance (no local dimming) = 308.4 nit
        fw[base + 0xB1] = 0x50  # Min luminance (no local dimming) = 0.304 nit
        v2.fix_edid_checksum(fw, base + 0x80)


def main():
    fw = bytearray(SRC.read_bytes())

    # 1. Bank 11 extension v3.0
    b11_code, b11_set, b11_get = build_bank11_v3()
    print(f"Bank 11 v3.0: {len(b11_code)} bytes (Set=0x{b11_set:04X}, Get=0x{b11_get:04X})")
    b11_off = 11 * 0x10000
    assert all(b == 0xFF for b in fw[b11_off + 0x5600 : b11_off + 0x5600 + len(b11_code)])
    fw[b11_off + 0x5600 : b11_off + 0x5600 + len(b11_code)] = b11_code

    # 2. Bank 2 stub
    b2_code, b2_set, b2_get = v2.build_bank2_stub(b11_set, b11_get)
    b2_off = 2 * 0x10000
    assert all(b == 0xFF for b in fw[b2_off + 0xFF00 : b2_off + 0x10000])
    fw[b2_off + 0xFF00 : b2_off + 0xFF00 + len(b2_code)] = b2_code
    assert fw[b2_off + 0x4801 : b2_off + 0x4803] == b"\x4c\xa8"
    fw[b2_off + 0x4801 : b2_off + 0x4803] = bytes([(b2_set >> 8) & 0xFF, b2_set & 0xFF])
    assert fw[b2_off + 0x6129 : b2_off + 0x612B] == b"\x63\xbd"
    fw[b2_off + 0x6129 : b2_off + 0x612B] = bytes([(b2_get >> 8) & 0xFF, b2_get & 0xFF])

    # 3. Fast boot (1200ms) + Omarchy boot logo
    assert fw[0x1BC6B:0x1BC6F] == bytes.fromhex("7F B8 7E 0B")
    fw[0x1BC6B:0x1BC6F] = bytes.fromhex("7F B0 7E 04")
    v2.patch_boot_logo(fw)

    # 4. EDIDs v3.0
    patch_edids_v3(fw)

    # 5. Preserve OTA unlock (SETB P3.2)
    for off in (0x00E136, 0x078B78):
        assert fw[off : off + 2] == b"\xc2\xb2"
        fw[off] = 0xD2

    # 6. Native 8051 Adaptive Overdrive selector in Bank 4 (0x4F2EA -> 0x4FF00)
    od_code = native_od.selector()
    assert fw[native_od.HOOK - 4 : native_od.HOOK + 6] == bytes.fromhex("90 cc 80 e0 12 c0 89 12 1b 88")
    assert len(od_code) <= 224 and fw[native_od.START : native_od.START + 256] == b"\xff" * 256
    fw[native_od.HOOK : native_od.HOOK + 3] = bytes.fromhex("12 ff 00")
    fw[native_od.START : native_od.START + len(od_code)] = od_code
    print(f"Bank 4 Native Adaptive OD: {len(od_code)} bytes at 0x{native_od.START:05X}")

    DST.write_bytes(fw)
    print(f"Wrote {DST} (SHA256={hashlib.sha256(fw).hexdigest()})")

    # Validate patched DP1 EDID with edid-decode!
    res = subprocess.run(["edid-decode"], input=bytes(fw[0x053ADE : 0x053ADE + 384]), capture_output=True)
    out = res.stdout.decode()
    for line in out.splitlines():
        if any(k in line for k in ("Display Range", "Min", "Max", "luminance", "Checksum", "FAIL", "error")):
            print("  EDID:", line)
    assert res.returncode == 0, f"edid-decode failed: {res.stderr.decode()}"

    # Diff sectors vs v2
    v2_bytes = V2_BIN.read_bytes()
    diffs = [s * 4096 for s in range(256) if fw[s * 4096 : (s + 1) * 4096] != v2_bytes[s * 4096 : (s + 1) * 4096]]
    print(f"Modified sectors vs v2.0 ({len(diffs)}): {[hex(s) for s in diffs]}")


if __name__ == "__main__":
    main()
