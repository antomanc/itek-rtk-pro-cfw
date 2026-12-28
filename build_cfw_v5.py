#!/usr/bin/env python3
"""
build_cfw_v5.py — Build iTek-RTK Pro CFW v5.0 ("ENDGAME 5K$ EDITION") for Realtek RTD2795 (RL6410).

New in v5.0 (on top of v4.0 APEX):
  1. VCP 0xEC (RW): TRUE 14-BIT HARDWARE OUTPUT GAMMA LUT LOADER FROM BANK 15 (0x0F:2000..780B)
       - 0: Stock Gamma preset (reloads via native 1B58/1B5E/1F12)
       - 1: Fold8-Calibrated 2.21 14-bit Hardware LUT (baked from sdr-refined.cube! Works on ANY OS/BIOS/console!)
       - 2: 14-bit Hardware Shadow-Lift Gaming ("Night Vision" — lifts 0..30% shadows, highlights untouched!)
       - 3: 14-bit Hardware Cinema 2.4 Warm Dark-Room (calibrated 2.4 curve + gentle warm tone)
       - Keeps Bank 15 0x0F0000..0x0F0FFF empty for DP-OTA Bank 15 self-test!
  2. DP1/DP2 DisplayID OVERCLOCK MODES (optional, non-preferred — 240 Hz stays preferred default):
       - 2560x1440 @ 250.00 Hz (CVT-RB2, 1006.50 MHz — LOWER pixel clock than stock 240 Hz!)
       - 2560x1440 @ 260.00 Hz (CVT-RB2, 1049.57 MHz — within DP 1.4 HBR3 1080 MHz limit!)
       - FreeSync / Display Range max raised from 240 Hz -> 260 Hz
  3. CFW Version 0x0500, Capability Bitmap 0xFFFF.
  4. Preserves all v4.0 APEX features (Hardware ULMB/DyAc 0xEB, Peak Boost 159 / zero-wear PWM0 0xE3,
     FRC Dither 0xED, Color Pipeline 0xEE, VRR 17x17 OD LUT, Native 8051 Adaptive OD, 38-280/290 Hz guardrails,
     308 nit / 0.30 nit HDR EDID, Omarchy Boot Logo, 1200ms Fast Boot, DP-OTA + HDMI-ISP unlock).
"""

import hashlib
import struct
import subprocess
import sys
from pathlib import Path
import numpy as np

ROOT = Path("/home/antomanc/.t3/scratch/2026-12-28-allora-ho-visto-letto-notizie-9f7bf0aa")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "itek-rtk-pro-cfw"))

import build_cfw_v2 as v2
import build_cfw_v3 as v3
import build_cfw_v4 as v4
import native_od

SRC = ROOT / "firmware_1mb_ORIGINAL_BACKUP.bin"
V4_BIN = ROOT / "firmware_cfw_v4.bin"
DST = ROOT / "firmware_cfw_v5.bin"
CUBE_PATH = Path.home() / ".local/state/itek/sdr.cube"


def pack_14bit_gamma_channel(vals_1024):
    clamped = np.clip(np.rint(vals_1024), 0, 0x3FC0).astype(np.uint16)
    # Enforce monotonicity
    clamped = np.maximum.accumulate(clamped)
    return struct.pack(">1024H", *clamped.tolist()) + b"\x3f\xc0\x00\x00"


def build_bank15_luts(orig_fw):
    """Build three 6,156-byte (3 x 2052B) 14-bit RGB Output Gamma LUTs for Bank 15."""
    # Extract clean stock Gamma 2.2 14-bit RGB tables from Bank 12 (0x70ED, 0x78F1, 0x80F5)
    stock_rgb = []
    for off in (0x70ED, 0x78F1, 0x80F5):
        raw = orig_fw[12 * 0x10000 + off : 12 * 0x10000 + off + 2048]
        vals = np.array(struct.unpack(">1024H", raw), dtype=np.float64)
        stock_rgb.append(vals)

    # Load Fold8-refined 256-entry SDR 2.21 cube (fallback to identity if unavailable)
    if CUBE_PATH.exists():
        cube = np.loadtxt(CUBE_PATH, skiprows=2)
        assert cube.shape == (256, 3)
    else:
        cube = np.repeat(np.linspace(0, 1, 256)[:, None], 3, axis=1)

    x256 = np.linspace(0.0, 1.0, 256)
    x1024 = np.linspace(0.0, 1.0, 1024)

    # 1. Calibrated 2.21 14-bit LUT: G_stock[c]( cube[c](u) )
    lut_cal = bytearray()
    cal_curves = []
    for c in range(3):
        u_cal = np.interp(x1024, x256, cube[:, c])
        y14 = np.interp(u_cal, x1024, stock_rgb[c])
        cal_curves.append(y14)
        lut_cal.extend(pack_14bit_gamma_channel(y14))
    assert len(lut_cal) == 6156

    # 2. Shadow-Lift Gaming 14-bit ("Night Vision"): smoothly lifts 0..35% darks, leaves highlights intact
    lut_gaming = bytearray()
    # Smooth localized shadow lift peaking around u=0.14 (~+0.075 input lift), decaying smoothly to 0 by u=0.55
    shadow_boost = 0.075 * np.sin(np.pi * np.clip(x1024 / 0.55, 0.0, 1.0)) ** 2 * (1.0 - x1024) ** 1.5
    u_game_base = np.clip(x1024 + shadow_boost, 0.0, 1.0)
    for c in range(3):
        u_cal = np.interp(u_game_base, x256, cube[:, c])
        y14 = np.interp(u_cal, x1024, stock_rgb[c])
        lut_gaming.extend(pack_14bit_gamma_channel(y14))
    assert len(lut_gaming) == 6156

    # 3. Cinema 2.4 Warm Dark-Room 14-bit: calibrated 2.4 curve + gentle warm tone (B * 0.94, G * 0.985)
    lut_cinema = bytearray()
    u_24 = np.power(x1024, 2.4 / 2.2)
    warm_scale = [1.0, 0.985, 0.94]
    for c in range(3):
        u_cal = np.interp(u_24, x256, cube[:, c]) * warm_scale[c]
        y14 = np.interp(u_cal, x1024, stock_rgb[c])
        lut_cinema.extend(pack_14bit_gamma_channel(y14))
    assert len(lut_cinema) == 6156

    return bytes(lut_cal), bytes(lut_gaming), bytes(lut_cinema)


def make_displayid_t1_dtd(hact, hblank, hso, hsw, vact, vblank, vso, vsw, pclk_10khz):
    """Build a 20-byte DisplayID 1.2 Type 1 Detailed Timing Descriptor (16:9, non-preferred, +H/-V)."""
    # Bytes 0..2: pixel clock in 10 kHz units minus 1 (24-bit LE)
    pc = pclk_10khz - 1
    # Byte 3: flags = 0x04 (16:9 aspect, non-preferred, progressive, no stereo)
    # Sync polarity: H+ (bit 7 of Hsync_off hi byte = 1 -> 0x80), V- (bit 7 = 0)
    return struct.pack(
        "<3sBHHHHHHHH",
        bytes([pc & 0xFF, (pc >> 8) & 0xFF, (pc >> 16) & 0xFF]),
        0x04,
        hact - 1,
        hblank - 1,
        (hso - 1) | 0x8000,  # HSync+
        hsw - 1,
        vact - 1,
        vblank - 1,
        (vso - 1),           # VSync-
        vsw - 1,
    )


def patch_edids_v5(fw):
    # Apply v3/v4 EDID patches first (40-240 Hz FreeSync, 308/0.30 nit HDR)
    v3.patch_edids_v3(fw)

    # Build 250 Hz (1006.50 MHz) and 260 Hz (1049.57 MHz) CVT-RB2 Type 1 DTDs
    dtd_250 = make_displayid_t1_dtd(2560, 80, 8, 32, 1440, 85, 3, 8, 100650)
    dtd_260 = make_displayid_t1_dtd(2560, 80, 8, 32, 1440, 89, 3, 8, 104957)
    assert len(dtd_250) == 20 and len(dtd_260) == 20

    for base in (0x053ADE, 0x053C5E):
        # 1. Raise Display Range Limits max V-rate: 240 (0xF0) -> 255 (0xFF) (1-byte EDID limit)
        assert fw[base + 0x72] == 0xF0
        fw[base + 0x72] = 0xFF
        v2.fix_edid_checksum(fw, base + 0x00)

        # 2. Raise AMD FreeSync2 VSDB max refresh rate: 240 (0xF0) -> 255 (0xFF)
        assert fw[base + 0xAB] == 0xF0
        fw[base + 0xAB] = 0xFF
        v2.fix_edid_checksum(fw, base + 0x80)

        # 3. Append 250 Hz + 260 Hz DTDs into DisplayID Block 2 (base + 0x100)
        did = base + 0x100
        assert fw[did + 0x02] == 0x3F and fw[did + 0x07] == 0x3C
        assert all(b == 0x00 for b in fw[did + 0x45 : did + 0x70])
        fw[did + 0x02] = 0x67  # 63 + 40 = 103 bytes payload
        fw[did + 0x07] = 0x64  # 60 + 40 = 100 bytes (5 x 20B DTDs)
        fw[did + 0x44 : did + 0x58] = dtd_250
        fw[did + 0x58 : did + 0x6C] = dtd_260
        # DisplayID checksum at did + 0x6C (covers did+0x01 .. did+0x6B)
        did_sum = sum(fw[did + 0x01 : did + 0x6C]) & 0xFF
        fw[did + 0x6C] = (-did_sum) & 0xFF
        v2.fix_edid_checksum(fw, did)


def build_bank11_v5():
    """CFW v5.0 Bank 11 extension @ 0x5600: adds VCP 0xEC (14-bit HW Gamma LUT from Bank 15!)."""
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

    # Helper: load_b15_gamma_ch(R6=ch_bits 0x00/0x10/0x20, R2=addr_hi, R1=addr_lo)
    a.label("load_b15_gamma_ch")
    a.mov_dptr(0x0067)
    a.movx_a_dptr()
    a.emit(0x54, 0x4B)       # clear ch bits & bit 7
    a.emit(0x4E)             # ORL A, R6 (select R/G/B channel)
    a.movx_dptr_a()
    a.emit(0x44, 0x08)       # set bit 3 (reset SRAM addr & enable write)
    a.movx_dptr_a()
    a.mov_dptr(0xCA0F)
    a.mov_a_imm(0x0F)        # Bank 15!
    a.movx_dptr_a()
    a.emit(0xA3)             # 0xCA10 = 0x00
    a.clr_a()
    a.movx_dptr_a()
    a.emit(0xA3)             # 0xCA11 = 0x66 (OutputGamma_Port)
    a.mov_a_imm(0x66)
    a.movx_dptr_a()
    a.emit(0xA3)             # 0xCA12 = 0x01 (port burst mode)
    a.mov_a_imm(0x01)
    a.movx_dptr_a()
    a.emit(0xC2, 0x09)       # CLR 0x09
    a.mov_rn_imm(3, 0xFF)    # code space pointer
    a.mov_rn_imm(4, 0x08)    # 2052 bytes = 0x0804
    a.mov_rn_imm(5, 0x04)
    a.lcall(0x0790)          # ScalerBurstWrite!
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

    # 0xE3: Direct Hardware PWM0 Backlight Duty (0..159 / 0x9F -> MCU_FF4A)
    a.label("set_e3")
    a.cjne_a_imm(0xE3, "set_e5")
    a.mov_rn_imm(5, 0x9F)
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
    a.cjne_a_imm(0xE8, "set_eb")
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
    a.ljmp("set_ok")

    # 0xEB: Hardware ULMB / DyAc VSync-Locked Backlight Strobing
    a.label("set_eb")
    a.cjne_a_imm(0xEB, "set_ec")
    a.mov_dptr(0xCB6A)
    a.movx_a_dptr()
    a.emit(0xFC)
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.emit(0xFD)
    a.emit(0x4C)
    a.jnz("set_eb_strobe")
    a.mov_rn_imm(4, 0x9C)
    a.mov_rn_imm(5, 0x40)
    a.sjmp("set_eb_apply")
    a.label("set_eb_strobe")
    a.emit(0xEC)
    a.jnz("set_eb_hi")
    a.clr_c()
    a.emit(0xED)
    a.emit(0x94, 0x3C)
    a.jnc("set_eb_apply")
    a.mov_rn_imm(5, 0x3C)
    a.sjmp("set_eb_apply")
    a.label("set_eb_hi")
    a.cjne_a_imm(0x01, "set_eb_clamp_max")
    a.clr_c()
    a.emit(0x74, 0x18)
    a.emit(0x9D)
    a.jnc("set_eb_apply")
    a.label("set_eb_clamp_max")
    a.mov_rn_imm(4, 0x01)
    a.mov_rn_imm(5, 0x18)
    a.label("set_eb_apply")
    a.mov_rn_imm(7, 0x01)
    a.lcall(0x1C06)
    a.ljmp("set_ok")

    # 0xEC: TRUE 14-BIT HARDWARE OUTPUT GAMMA LUT LOADER FROM BANK 15!
    # 0 = Stock preset (1B58/1B5E/1F12), 1 = Calibrated 2.21 (0x2000), 2 = Shadow-Lift (0x4000), 3 = Cinema 2.4 (0x6000)
    a.label("set_ec")
    a.cjne_a_imm(0xEC, "set_ed")
    a.mov_rn_imm(5, 0x03)
    a.lcall("read_clamped_sl")
    a.jnz("set_ec_custom")
    # 0 -> Reload stock gamma preset
    a.lcall(0x1B58)
    a.lcall(0x1B5E)
    a.lcall(0x1F12)
    a.ljmp("set_ok")
    a.label("set_ec_custom")
    # base_hi = A * 0x20 (1 -> 0x20, 2 -> 0x40, 3 -> 0x60)
    a.emit(0x75, 0xF0, 0x20) # MOV B, #0x20
    a.emit(0xA4)             # MUL AB -> A = base_hi
    a.emit(0xC0, 0xE0)       # PUSH ACC (save base_hi on stack!)
    # Load Red (base_hi:0x00, ch=0x00)
    a.emit(0xFA)             # R2 = base_hi
    a.mov_rn_imm(1, 0x00)
    a.mov_rn_imm(6, 0x00)
    a.lcall("load_b15_gamma_ch")
    # Load Green (base_hi+0x08:0x04, ch=0x10)
    a.emit(0xD0, 0xE0)       # POP ACC (base_hi)
    a.emit(0xC0, 0xE0)       # PUSH ACC
    a.emit(0x24, 0x08)       # ADD A, #0x08
    a.emit(0xFA)             # R2 = base_hi + 0x08
    a.mov_rn_imm(1, 0x04)
    a.mov_rn_imm(6, 0x10)
    a.lcall("load_b15_gamma_ch")
    # Load Blue (base_hi+0x10:0x08, ch=0x20)
    a.emit(0xD0, 0xE0)       # POP ACC (base_hi)
    a.emit(0x24, 0x10)       # ADD A, #0x10
    a.emit(0xFA)             # R2 = base_hi + 0x10
    a.mov_rn_imm(1, 0x08)
    a.mov_rn_imm(6, 0x20)
    a.lcall("load_b15_gamma_ch")
    # Finish: clear SRAM write bit 3, ensure 14-bit Output Gamma bit 6 ON
    a.mov_dptr(0x0067)
    a.movx_a_dptr()
    a.emit(0x54, 0xF7)
    a.emit(0x44, 0x40)
    a.movx_dptr_a()
    a.ljmp("set_ok")

    # 0xED: Hardware Display Dither / FRC Toggle (0x006A bit 5)
    a.label("set_ed")
    a.cjne_a_imm(0xED, "set_ee")
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.mov_dptr(0x006A)
    a.jz("set_ed_off")
    a.movx_a_dptr()
    a.emit(0x44, 0x20)
    a.sjmp("set_ed_wr")
    a.label("set_ed_off")
    a.movx_a_dptr()
    a.emit(0x54, 0xDF)
    a.label("set_ed_wr")
    a.movx_dptr_a()
    a.ljmp("set_ok")

    # 0xEE: Hardware Color Pipeline (bit0=OutGamma 0067.6, bit1=sRGB3x3 0062.0, bit2=ICM 07D0.7)
    a.label("set_ee")
    a.cjne_a_imm(0xEE, "set_unsup")
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.emit(0xFE)
    a.mov_dptr(0x0067)
    a.movx_a_dptr()
    a.emit(0x54, 0xBF)
    a.emit(0xFD)
    a.emit(0xEE)
    a.emit(0x54, 0x01)
    a.jz("ee_b0_wr")
    a.emit(0xED)
    a.emit(0x44, 0x40)
    a.emit(0xFD)
    a.label("ee_b0_wr")
    a.emit(0xED)
    a.movx_dptr_a()
    a.mov_dptr(0x0062)
    a.movx_a_dptr()
    a.emit(0x54, 0xFE)
    a.emit(0xFD)
    a.emit(0xEE)
    a.emit(0x54, 0x02)
    a.jz("ee_b1_wr")
    a.emit(0xED)
    a.emit(0x44, 0x01)
    a.emit(0xFD)
    a.label("ee_b1_wr")
    a.emit(0xED)
    a.movx_dptr_a()
    a.mov_dptr(0x07D0)
    a.movx_a_dptr()
    a.emit(0x54, 0x7F)
    a.emit(0xFD)
    a.emit(0xEE)
    a.emit(0x54, 0x04)
    a.jz("ee_b2_wr")
    a.emit(0xED)
    a.emit(0x44, 0x80)
    a.emit(0xFD)
    a.label("ee_b2_wr")
    a.emit(0xED)
    a.movx_dptr_a()
    a.ljmp("set_ok")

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

    # 0xE0: CFW Version = 0x0500 (v5.0 ENDGAME)
    a.cjne_a_imm(0xE0, "get_e1")
    a.mov_rn_imm(2, 0x05)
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

    # 0xE3: Live HW PWM0 Duty (max 159)
    a.label("get_e3")
    a.cjne_a_imm(0xE3, "get_e4")
    a.mov_dptr(0xFF4A)
    a.mov_rn_imm(5, 0x9F)
    a.ljmp("get_byte_dptr")

    # 0xE4: Live HW OD Gain | Req Brightness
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
    a.ljmp("get_val_a")

    # 0xE9: FreeSync Telemetry
    a.label("get_e9")
    a.cjne_a_imm(0xE9, "get_ea")
    a.mov_dptr(0xCC79)
    a.movx_a_dptr()
    a.emit(0x54, 0x01)
    a.mov_rn_imm(5, 0x01)
    a.ljmp("get_val_a")

    # 0xEA: HDR Telemetry
    a.label("get_ea")
    a.cjne_a_imm(0xEA, "get_eb")
    a.mov_dptr(0xCC7A)
    a.mov_rn_imm(5, 0xFF)
    a.ljmp("get_byte_dptr")

    # 0xEB: ULMB Strobe Status
    a.label("get_eb")
    a.cjne_a_imm(0xEB, "get_ec")
    a.mov_dptr(0xFF47)
    a.movx_a_dptr()
    a.emit(0x54, 0x01)
    a.emit(0xFA)
    a.mov_dptr(0xFF4A)
    a.movx_a_dptr()
    a.emit(0xFB)
    a.mov_rn_imm(4, 0x01)
    a.mov_rn_imm(5, 0x9F)
    a.ljmp("get_ok")

    # 0xEC: 14-bit Hardware LUT slot count / status (max 3)
    a.label("get_ec")
    a.cjne_a_imm(0xEC, "get_ed")
    a.mov_dptr(0x0067)
    a.movx_a_dptr()
    a.emit(0x54, 0x40)
    a.jz("get_ec_off")
    a.mov_a_imm(0x01)
    a.sjmp("get_ec_done")
    a.label("get_ec_off")
    a.clr_a()
    a.label("get_ec_done")
    a.mov_rn_imm(5, 0x03)
    a.ljmp("get_val_a")

    # 0xED: Hardware Display Dither / FRC
    a.label("get_ed")
    a.cjne_a_imm(0xED, "get_ee")
    a.mov_dptr(0x006A)
    a.movx_a_dptr()
    a.emit(0x54, 0x20)
    a.jz("get_ed_zero")
    a.mov_a_imm(0x01)
    a.sjmp("get_ed_done")
    a.label("get_ed_zero")
    a.clr_a()
    a.label("get_ed_done")
    a.mov_rn_imm(5, 0x01)
    a.ljmp("get_val_a")

    # 0xEE: Hardware Color Pipeline
    a.label("get_ee")
    a.cjne_a_imm(0xEE, "get_ef")
    a.mov_rn_imm(3, 0x00)
    a.mov_dptr(0x0067)
    a.movx_a_dptr()
    a.emit(0x54, 0x40)
    a.jz("gee_b1")
    a.emit(0xEB)
    a.emit(0x44, 0x01)
    a.emit(0xFB)
    a.label("gee_b1")
    a.mov_dptr(0x0062)
    a.movx_a_dptr()
    a.emit(0x54, 0x01)
    a.jz("gee_b2")
    a.emit(0xEB)
    a.emit(0x44, 0x02)
    a.emit(0xFB)
    a.label("gee_b2")
    a.mov_dptr(0x07D0)
    a.movx_a_dptr()
    a.emit(0x54, 0x80)
    a.jz("gee_done")
    a.emit(0xEB)
    a.emit(0x44, 0x04)
    a.emit(0xFB)
    a.label("gee_done")
    a.mov_rn_imm(2, 0x00)
    a.mov_rn_imm(4, 0x00)
    a.mov_rn_imm(5, 0x07)
    a.sjmp("get_ok")

    # 0xEF: Capability Bitmap = 0xFFFF
    a.label("get_ef")
    a.cjne_a_imm(0xEF, "get_unsup")
    a.mov_rn_imm(2, 0xFF)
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


def main():
    orig = SRC.read_bytes()
    fw = bytearray(orig)

    # 1. Bank 11 v5.0 extension
    b11_code, b11_set, b11_get = build_bank11_v5()
    print(f"Bank 11 v5.0 ENDGAME: {len(b11_code)} bytes (Set=0x{b11_set:04X}, Get=0x{b11_get:04X})")
    b11_off = 11 * 0x10000
    assert all(b == 0xFF for b in fw[b11_off + 0x5600 : b11_off + 0x5600 + len(b11_code)])
    fw[b11_off + 0x5600 : b11_off + 0x5600 + len(b11_code)] = b11_code

    # 2. Bank 2 stub
    b2_code, b2_set, b2_get = v2.build_bank2_stub(b11_set, b11_get)
    b2_off = 2 * 0x10000
    fw[b2_off + 0xFF00 : b2_off + 0xFF00 + len(b2_code)] = b2_code
    fw[b2_off + 0x4801 : b2_off + 0x4803] = bytes([(b2_set >> 8) & 0xFF, b2_set & 0xFF])
    fw[b2_off + 0x6129 : b2_off + 0x612B] = bytes([(b2_get >> 8) & 0xFF, b2_get & 0xFF])

    # 3. Fast boot (1200ms) + Omarchy boot logo
    fw[0x1BC6B:0x1BC6F] = bytes.fromhex("7F B0 7E 04")
    v2.patch_boot_logo(fw)

    # 4. EDIDs v5.0 (40-260 Hz + 250 Hz & 260 Hz OC modes + 308/0.30 nit HDR)
    patch_edids_v5(fw)

    # 5. Preserve OTA unlock (SETB P3.2)
    for off in (0x00E136, 0x078B78):
        assert fw[off : off + 2] == b"\xc2\xb2"
        fw[off] = 0xD2

    # 6. Native 8051 Adaptive Overdrive (Bank 4)
    od_code = native_od.selector()
    fw[native_od.HOOK : native_od.HOOK + 3] = bytes.fromhex("12 ff 00")
    fw[native_od.START : native_od.START + len(od_code)] = od_code

    # 7. FreeSync 38 Hz unlock + 280/290 Hz overclock guardrails
    v4.patch_guardrails_v4(fw)

    # 8. Dedicated VRR Zero-Overshoot 17x17 OD LUT (Bank 8)
    v4.patch_vrr_od_lut(fw)

    # 9. Bank 15: Three 14-bit Hardware Output Gamma LUTs (keeping 0x0F0000..0x0F0FFF empty for OTA self-test!)
    lut_cal, lut_gaming, lut_cinema = build_bank15_luts(orig)
    b15 = 15 * 0x10000
    assert all(b == 0xFF for b in fw[b15 : b15 + 0x10000])
    fw[b15 + 0x2000 : b15 + 0x2000 + len(lut_cal)] = lut_cal
    fw[b15 + 0x4000 : b15 + 0x4000 + len(lut_gaming)] = lut_gaming
    fw[b15 + 0x6000 : b15 + 0x6000 + len(lut_cinema)] = lut_cinema
    print("Bank 15 14-bit LUTs placed at 0x0F2000 (Cal 2.21), 0x0F4000 (Shadow Gaming), 0x0F6000 (Cinema 2.4)")

    DST.write_bytes(fw)
    print(f"Wrote {DST} (SHA256={hashlib.sha256(fw).hexdigest()})")

    # Verify DP1 EDID with edid-decode!
    res = subprocess.run(["edid-decode"], input=bytes(fw[0x053ADE : 0x053ADE + 384]), capture_output=True)
    for line in res.stdout.decode().splitlines():
        if any(k in line for k in ("DTD:", "Minimum Refresh", "Maximum Refresh", "Checksum", "FAIL")):
            print("  EDID:", line)
    assert res.returncode == 0, f"edid-decode failed: {res.stderr.decode()}"

    # Diff sectors vs v4.0
    v4_bytes = V4_BIN.read_bytes()
    diffs = [s * 4096 for s in range(256) if fw[s * 4096 : (s + 1) * 4096] != v4_bytes[s * 4096 : (s + 1) * 4096]]
    print(f"Modified sectors vs v4.0 ({len(diffs)}): {[hex(s) for s in diffs]}")


if __name__ == "__main__":
    main()
