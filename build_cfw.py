#!/usr/bin/env python3
"""
build_cfw_v2.py — Build iTek-RTK Pro CFW v2.0 ("1000x Edition") for Realtek RTD2795 (RL6410).

Features:
  - Bank 2 -> Bank 11 native Keil bank-switched extension (43.7 KB free space at B11:5600+)
  - Full DDC/CI Custom VCP Suite (0xE0..0xEA, 0xEF):
      0xE0 (RO): CFW Version = 0x0200 (v2.0)
      0xE1 (RW): Native Overdrive Gain (0..127 -> CC80 + 1FB4)
      0xE2 (RW): Native Overdrive Enable (0..1 -> CC7F.7 + 1FB4; Get returns HW 03A1.7 | User CC7F.7)
      0xE3 (RO): Live Hardware PWM0 Duty (MCU_FF4A, max 120)
      0xE4 (RO): Live Hardware OD Gain (03A3) | Requested Brightness (CC57)
      0xE5 (RW): Native 14-bit Gamma Preset (0..4 -> CC18+N[2:0] + 1B58/1B5E/1F12)
      0xE6 (RW): Native Color Effect / Picture Mode (0..5 -> CC17+N[3:0] + 1B58/1B5E/1BB2)
      0xE7 (RW): Native Ultra Vivid (0..3 -> CC18+N[7:6] + 1B58/1B5E/1BA0)
      0xE8 (RW): Native DCR Dynamic Contrast (0..1 -> bit 00 + 1F30 + CC7F.6)
      0xE9 (RO): FreeSync / VRR requested state (CC79.0)
      0xEA (RO): HDR mode telemetry (CC7A)
      0xEF (RO): Capability Bitmap = 0x07FF
  - Fast Boot / Wake: Boot splash timer reduced (3000ms -> 1200ms at B01:BC6B)
  - All 4 EDIDs fixed (DP1/DP2 200Hz 16:9 + 597x335mm; HDMI1/HDMI2 597x335mm)
  - DisplayPort-OTA Unlock preserved (B00:E136 & B07:8B78 SETB P3.2)
"""

import argparse
import hashlib
from pathlib import Path

from dis8051 import disasm_bank

SRC = "./firmware_1mb_ORIGINAL_BACKUP.bin"
DST = "./firmware_cfw_v2.bin"


class Asm8051:
    def __init__(self, origin):
        self.origin = origin
        self.ops = []
        self.labels = {}

    def label(self, name):
        self.ops.append(("LABEL", name))

    def emit(self, *bs):
        self.ops.append(("RAW", bytes(bs)))

    def mov_dptr(self, addr):
        self.emit(0x90, (addr >> 8) & 0xFF, addr & 0xFF)

    def mov_a_imm(self, v):
        self.emit(0x74, v & 0xFF)

    def mov_rn_imm(self, n, v):
        self.emit(0x78 + n, v & 0xFF)

    def movx_a_dptr(self):
        self.emit(0xE0)

    def movx_dptr_a(self):
        self.emit(0xF0)

    def clr_a(self):
        self.emit(0xE4)

    def clr_c(self):
        self.emit(0xC3)

    def ret(self):
        self.emit(0x22)

    def ljmp(self, target):
        if isinstance(target, int):
            self.emit(0x02, (target >> 8) & 0xFF, target & 0xFF)
        else:
            self.ops.append(("LJMP", target))

    def lcall(self, target):
        if isinstance(target, int):
            self.emit(0x12, (target >> 8) & 0xFF, target & 0xFF)
        else:
            self.ops.append(("LCALL", target))

    def sjmp(self, lbl):
        self.ops.append(("REL2", 0x80, lbl))

    def jz(self, lbl):
        self.ops.append(("REL2", 0x60, lbl))

    def jnz(self, lbl):
        self.ops.append(("REL2", 0x70, lbl))

    def jc(self, lbl):
        self.ops.append(("REL2", 0x40, lbl))

    def jnc(self, lbl):
        self.ops.append(("REL2", 0x50, lbl))

    def cjne_a_imm(self, imm, lbl):
        self.ops.append(("CJNE", imm & 0xFF, lbl))

    def assemble(self):
        pc = self.origin
        self.labels = {}
        for item in self.ops:
            k = item[0]
            if k == "LABEL":
                self.labels[item[1]] = pc
            elif k == "RAW":
                pc += len(item[1])
            elif k in ("LJMP", "LCALL", "CJNE"):
                pc += 3
            elif k == "REL2":
                pc += 2
        out = bytearray()
        pc = self.origin
        for item in self.ops:
            k = item[0]
            if k == "LABEL":
                continue
            elif k == "RAW":
                out.extend(item[1])
                pc += len(item[1])
            elif k in ("LJMP", "LCALL"):
                addr = self.labels[item[1]]
                out.extend([0x02 if k == "LJMP" else 0x12, (addr >> 8) & 0xFF, addr & 0xFF])
                pc += 3
            elif k == "REL2":
                pc += 2
                rel = self.labels[item[2]] - pc
                assert -128 <= rel <= 127, f"Branch out of range to {item[2]}: {rel}"
                out.extend([item[1], rel & 0xFF])
            elif k == "CJNE":
                pc += 3
                rel = self.labels[item[2]] - pc
                assert -128 <= rel <= 127, f"CJNE out of range to {item[2]}: {rel}"
                out.extend([0xB4, item[1], rel & 0xFF])
        return bytes(out)


def build_bank2_stub(b11_set_addr, b11_get_addr):
    """Tiny 27-byte Bank 2 dispatcher calling Bank 11 via Keil switcher 0x015C."""
    a = Asm8051(0xFF00)

    a.label("b2_set")
    a.mov_dptr(b11_set_addr)
    a.lcall(0x015C)          # Switch to Bank 11, run b11_set, auto-restore Bank 2!
    a.emit(0xEF)             # MOV A, R7 (1=handled, 0=unsupported)
    a.jz("b2_set_unsup")
    a.ret()
    a.label("b2_set_unsup")
    a.ljmp(0x4CA8)

    a.label("b2_get")
    a.mov_dptr(b11_get_addr)
    a.lcall(0x015C)          # Switch to Bank 11, run b11_get, auto-restore Bank 2!
    a.emit(0xEE)             # MOV A, R6 (1=handled, 0=unsupported)
    a.jz("b2_get_unsup")
    a.mov_rn_imm(7, 0x00)    # VCP type = 0 (Set Parameter)
    a.ljmp(0x63B8)           # Stock SetVCPReplyValue + TX!
    a.label("b2_get_unsup")
    a.ljmp(0x63BD)

    code = a.assemble()
    return code, a.labels["b2_set"], a.labels["b2_get"]


def build_bank11_extension():
    """Full CFW v2.0 VCP engine in Bank 11 starting at 0x5600 (43.7 KB free!)."""
    a = Asm8051(0x5600)

    # Entry points at fixed offsets for clean dispatch
    a.label("entry_set")
    a.ljmp("b11_set")
    a.label("entry_get")
    a.ljmp("b11_get")

    # ============================================================
    # Helper: calc_region_dptr(base_lo in R6 -> DPTR = 0xCC00 + R6 + 0x19 * settings_index)
    # Uses native sequence: LCALL 1B58 -> R5=R7 -> R7=[0xCC6F] -> LCALL 1B28 -> R7*0x19 + R6
    # Preserves nothing except DPTR on return (safe, we reload SL from 0xCB6B after).
    # ============================================================
    a.label("calc_region_dptr")
    a.emit(0xC0, 0x06)       # PUSH 0x06 (save base_lo: 0x17 or 0x18)
    a.lcall(0x1B58)          # current selected region -> R7
    a.emit(0xAD, 0x07)       # MOV R5, 0x07
    a.mov_dptr(0xCC6F)
    a.movx_a_dptr()
    a.emit(0xFF)             # MOV R7, A
    a.lcall(0x1B28)          # settings_index -> R7
    a.emit(0xEF)             # MOV A, R7
    a.emit(0x75, 0xF0, 0x19) # MOV B, #0x19
    a.emit(0xA4)             # MUL AB (A=lo, B=hi)
    a.emit(0xD0, 0x06)       # POP 0x06 (base_lo)
    a.emit(0x2E)             # ADD A, R6
    a.emit(0xF5, 0x82)       # MOV DPL, A
    a.emit(0xE5, 0xF0)       # MOV A, B
    a.emit(0x34, 0xCC)       # ADDC A, #0xCC
    a.emit(0xF5, 0x83)       # MOV DPH, A
    a.ret()

    # ============================================================
    # Helper: clamp_sl(max_val in R5) -> returns clamped SL (0..R5) in A
    # ============================================================
    a.label("read_clamped_sl")
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.emit(0xFF)             # MOV R7, A (raw SL)
    a.clr_c()
    a.emit(0xED)             # MOV A, R5 (max)
    a.emit(0x9F)             # SUBB A, R7 (C=1 if R7 > max)
    a.jc("clamp_use_max")
    a.emit(0xEF)             # MOV A, R7
    a.ret()
    a.label("clamp_use_max")
    a.emit(0xED)             # MOV A, R5
    a.ret()

    # ============================================================
    # SET VCP HANDLER (returns R7=1 if handled, R7=0 if unsupported)
    # ============================================================
    a.label("b11_set")
    a.mov_dptr(0xCB69)
    a.movx_a_dptr()

    # --- VCP 0xE1: Native Overdrive Gain (0..127) ---
    a.cjne_a_imm(0xE1, "set_e2")
    a.mov_rn_imm(5, 0x7F)
    a.lcall("read_clamped_sl")
    a.mov_dptr(0xCC80)
    a.movx_dptr_a()
    a.lcall(0x1FB4)
    a.ljmp("set_ok")

    # --- VCP 0xE2: Native Overdrive Enable (0..1) ---
    a.label("set_e2")
    a.cjne_a_imm(0xE2, "set_e5")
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

    # --- VCP 0xE5: Native 14-bit Gamma Preset (0..4 -> CC18+N[2:0] + 1B58/1B5E/1F12) ---
    a.label("set_e5")
    a.cjne_a_imm(0xE5, "set_e6")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.emit(0xC0, 0x82)       # PUSH DPL
    a.emit(0xC0, 0x83)       # PUSH DPH
    a.mov_rn_imm(5, 0x04)
    a.lcall("read_clamped_sl")
    a.emit(0xFE)             # R6 = new_gamma (0..4)
    a.emit(0xD0, 0x83)       # POP DPH
    a.emit(0xD0, 0x82)       # POP DPL
    a.movx_a_dptr()
    a.emit(0x54, 0xF8)       # ANL A, #0xF8
    a.emit(0x4E)             # ORL A, R6
    a.movx_dptr_a()
    a.lcall(0x1B58)
    a.lcall(0x1B5E)
    a.lcall(0x1F12)
    a.ljmp("set_ok")

    # --- VCP 0xE6: Native Color Effect / Picture Mode (0..5 -> CC17+N[3:0] + 1B58/1B5E/1BB2) ---
    a.label("set_e6")
    a.cjne_a_imm(0xE6, "set_e7")
    a.mov_rn_imm(6, 0x17)
    a.lcall("calc_region_dptr")
    a.emit(0xC0, 0x82)
    a.emit(0xC0, 0x83)
    a.mov_rn_imm(5, 0x05)
    a.lcall("read_clamped_sl")
    a.emit(0xFE)             # R6 = new_effect (0..5)
    a.emit(0xD0, 0x83)
    a.emit(0xD0, 0x82)
    a.movx_a_dptr()
    a.emit(0x54, 0xF0)       # ANL A, #0xF0
    a.emit(0x4E)             # ORL A, R6
    a.movx_dptr_a()
    a.lcall(0x1B58)
    a.lcall(0x1B5E)
    a.lcall(0x1BB2)
    a.ljmp("set_ok")

    # --- VCP 0xE7: Native Ultra Vivid (0..3 -> CC18+N[7:6] + 1B58/1B5E/1BA0) ---
    a.label("set_e7")
    a.cjne_a_imm(0xE7, "set_e8")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.emit(0xC0, 0x82)
    a.emit(0xC0, 0x83)
    a.mov_rn_imm(5, 0x03)
    a.lcall("read_clamped_sl")
    a.emit(0x03)             # RR A
    a.emit(0x03)             # RR A (bits 1:0 -> bits 7:6!)
    a.emit(0x54, 0xC0)       # ANL A, #0xC0
    a.emit(0xFE)             # R6 = new_uvivid << 6
    a.emit(0xD0, 0x83)
    a.emit(0xD0, 0x82)
    a.movx_a_dptr()
    a.emit(0x54, 0x3F)       # ANL A, #0x3F
    a.emit(0x4E)             # ORL A, R6
    a.movx_dptr_a()
    a.lcall(0x1B58)
    a.lcall(0x1B5E)
    a.lcall(0x1BA0)
    a.ljmp("set_ok")

    # --- VCP 0xE8: Native DCR Dynamic Contrast (0..1 -> bit 00 + 1F30 + CC7F.6) ---
    a.label("set_e8")
    a.cjne_a_imm(0xE8, "set_unsup")
    a.mov_dptr(0xCB6B)
    a.movx_a_dptr()
    a.jz("set_e8_off")
    a.emit(0xD2, 0x00)       # SETB 0x00 (DCR enable)
    a.lcall(0x1F30)
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x44, 0x40)       # ORL A, #0x40
    a.movx_dptr_a()
    a.ljmp("set_ok")
    a.label("set_e8_off")
    a.emit(0xC2, 0x00)       # CLR 0x00 (DCR disable)
    a.lcall(0x1F30)
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x54, 0xBF)       # ANL A, #0xBF
    a.movx_dptr_a()

    a.label("set_ok")
    a.mov_rn_imm(7, 0x01)    # handled = 1
    a.ret()

    a.label("set_unsup")
    a.mov_rn_imm(7, 0x00)    # handled = 0
    a.ret()

    # ============================================================
    # GET VCP HANDLER (returns R6=1, R4:R5=max, R2:R3=val; or R6=0 if unsupported)
    # ============================================================
    a.label("b11_get")
    a.mov_dptr(0xCB69)
    a.movx_a_dptr()

    # --- VCP 0xE0: CFW Version = 0x0200 (v2.0) ---
    a.cjne_a_imm(0xE0, "get_e1")
    a.mov_rn_imm(2, 0x02)
    a.mov_rn_imm(3, 0x00)
    a.ljmp("get_max_ffff")

    # --- VCP 0xE1: Native OD Gain (0xCC80, max 127) ---
    a.label("get_e1")
    a.cjne_a_imm(0xE1, "get_e2")
    a.mov_dptr(0xCC80)
    a.mov_rn_imm(5, 0x7F)
    a.ljmp("get_byte_dptr")

    # --- VCP 0xE2: OD Status (SH=HW 03A1.7, SL=User CC7F.7) ---
    a.label("get_e2")
    a.cjne_a_imm(0xE2, "get_e3")
    a.mov_dptr(0x03A1)
    a.movx_a_dptr()
    a.emit(0x23)             # RL A
    a.emit(0x54, 0x01)
    a.emit(0xFA)             # R2 = HW active
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x23)
    a.emit(0x54, 0x01)
    a.emit(0xFB)             # R3 = User setting
    a.mov_rn_imm(4, 0x01)
    a.mov_rn_imm(5, 0x01)
    a.ljmp("get_ok")

    # --- VCP 0xE3: Live HW PWM0 Duty (MCU_FF4A, max 120 = 0x78) ---
    a.label("get_e3")
    a.cjne_a_imm(0xE3, "get_e4")
    a.mov_dptr(0xFF4A)
    a.mov_rn_imm(5, 0x78)
    a.ljmp("get_byte_dptr")

    # --- VCP 0xE4: Live HW OD Gain (03A3) | Requested Brightness (CC57) ---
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

    # --- VCP 0xE5: Native Gamma Preset (CC18+N & 0x07, max 4) ---
    a.label("get_e5")
    a.cjne_a_imm(0xE5, "get_e6")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.movx_a_dptr()
    a.emit(0x54, 0x07)
    a.mov_rn_imm(5, 0x04)
    a.ljmp("get_val_a")

    # --- VCP 0xE6: Native Color Effect (CC17+N & 0x0F, max 5) ---
    a.label("get_e6")
    a.cjne_a_imm(0xE6, "get_e7")
    a.mov_rn_imm(6, 0x17)
    a.lcall("calc_region_dptr")
    a.movx_a_dptr()
    a.emit(0x54, 0x0F)
    a.mov_rn_imm(5, 0x05)
    a.ljmp("get_val_a")

    # --- VCP 0xE7: Native Ultra Vivid ((CC18+N >> 6) & 0x03, max 3) ---
    a.label("get_e7")
    a.cjne_a_imm(0xE7, "get_e8")
    a.mov_rn_imm(6, 0x18)
    a.lcall("calc_region_dptr")
    a.movx_a_dptr()
    a.emit(0x23)             # RL A
    a.emit(0x23)             # RL A (bits 7:6 -> bits 1:0!)
    a.emit(0x54, 0x03)
    a.mov_rn_imm(5, 0x03)
    a.ljmp("get_val_a")

    # --- VCP 0xE8: Native DCR ((CC7F >> 6) & 1, max 1) ---
    a.label("get_e8")
    a.cjne_a_imm(0xE8, "get_e9")
    a.mov_dptr(0xCC7F)
    a.movx_a_dptr()
    a.emit(0x23)
    a.emit(0x23)
    a.emit(0x54, 0x01)
    a.mov_rn_imm(5, 0x01)
    a.sjmp("get_val_a")

    # --- VCP 0xE9: FreeSync Telemetry (CC79.0, max 1) ---
    a.label("get_e9")
    a.cjne_a_imm(0xE9, "get_ea")
    a.mov_dptr(0xCC79)
    a.movx_a_dptr()
    a.emit(0x54, 0x01)
    a.mov_rn_imm(5, 0x01)
    a.sjmp("get_val_a")

    # --- VCP 0xEA: HDR Telemetry (CC7A, max 0xFF) ---
    a.label("get_ea")
    a.cjne_a_imm(0xEA, "get_ef")
    a.mov_dptr(0xCC7A)
    a.mov_rn_imm(5, 0xFF)
    a.sjmp("get_byte_dptr")

    # --- VCP 0xEF: Capability Bitmap = 0x07FF (E0..EA) ---
    a.label("get_ef")
    a.cjne_a_imm(0xEF, "get_unsup")
    a.mov_rn_imm(2, 0x07)
    a.mov_rn_imm(3, 0xFF)

    a.label("get_max_ffff")
    a.mov_rn_imm(4, 0xFF)
    a.mov_rn_imm(5, 0xFF)
    a.sjmp("get_ok")

    a.label("get_byte_dptr")
    a.movx_a_dptr()
    a.label("get_val_a")
    a.emit(0xFB)             # R3 = A
    a.mov_rn_imm(2, 0x00)
    a.mov_rn_imm(4, 0x00)

    a.label("get_ok")
    a.mov_rn_imm(6, 0x01)    # handled = 1
    a.ret()

    a.label("get_unsup")
    a.mov_rn_imm(6, 0x00)    # handled = 0
    a.ret()

    code = a.assemble()
    return code, a.labels["entry_set"], a.labels["entry_get"]


def fix_edid_checksum(buf, blk_start):
    s = sum(buf[blk_start : blk_start + 127]) & 0xFF
    buf[blk_start + 127] = (-s) & 0xFF


def patch_edids(fw):
    for base in (0x053ADE, 0x053C5E):
        assert fw[base + 0xD1] == 0x63
        fw[base + 0xD1] = 0x4F
        fix_edid_checksum(fw, base + 0x80)
        assert fw[base + 0x133] == 0x00
        fw[base + 0x133] = 0x04
        did_len = fw[base + 0x102]
        did_sum = sum(fw[base + 0x101 : base + 0x105 + did_len]) & 0xFF
        fw[base + 0x105 + did_len] = (-did_sum) & 0xFF
        fix_edid_checksum(fw, base + 0x100)

    for base in (0x053DDE, 0x053EDE):
        assert fw[base + 0xE1] == 0x50
        fw[base + 0xE1] = 0x4F
        assert fw[base + 0xF3] == 0x6E
        fw[base + 0xF3] = 0x4F
        fix_edid_checksum(fw, base + 0x80)


def patch_boot_logo(fw):
    """Replace stock iTek 69x16 tile map at B00:4764..4BC3 with official-style OMARCHY boot splash!"""
    # 69x16 pixel-art adapted directly from /usr/share/omarchy/logo.txt (0x0E = solid fg, 0x03 = bg)
    art = [
        "                                                                     ",  # R00
        "               ###                                                   ",  # R01 (Omarchy M crown)
        "               ###                                                   ",  # R02
        "   #####    #########    #####    #####    #####   ##   ##  ##   ##  ",  # R03
        "  ##   ##  ##  ###  ##  ##   ##  ##   ##  ##   ##  ##   ##  ##   ##  ",  # R04
        "  ##   ##  ##  ###  ##  ##   ##  ##   ##  ##       ##   ##  ##   ##  ",  # R05
        "  ##   ##  ##  ###  ##  #######  ######   ##       #######  #######  ",  # R06
        "  ##   ##  ##  ###  ##  ##   ##  ##  ##   ##       ##   ##       ##  ",  # R07
        "  ##   ##  ##  ###  ##  ##   ##  ##   ##  ##   ##  ##   ##  ##   ##  ",  # R08
        "  ##   ##  ##  ###  ##  ##   ##  ##   ##  ##   ##  ##   ##  ##   ##  ",  # R09
        "   #####   ##  ###  ##  ##   ##  ##   ##   #####   ##   ##   #####   ",  # R10
        "                                                                     ",  # R11
        "  #################################################################  ",  # R12
        "                                                                     ",  # R13
        "                       # # # # # # # # # # #                         ",  # R14
        "                                                                     ",  # R15
    ]
    assert len(art) == 16 and all(len(r) == 69 for r in art)

    pos = 0x4764
    for r, row in enumerate(art):
        fw[pos : pos + 69] = bytes(0x0E if ch == "#" else 0x03 for ch in row)
        fw[pos + 69] = 0xFF if r == 15 else 0xFE
        pos += 70

    print("\n=== CUSTOM OMARCHY BOOT LOGO PREVIEW (69x16) ===")
    for r, row in enumerate(art):
        print(f"R{r:02d}: |{row.replace('#', '█')}|")


def main():
    parser = argparse.ArgumentParser(description="Build a v2 image offline from a matching 1 MiB dump.")
    parser.add_argument("source", type=Path, nargs="?", default=Path(SRC))
    parser.add_argument("output", type=Path, nargs="?", default=Path(DST))
    args = parser.parse_args()
    if not __debug__:
        parser.error("Build checks require Python assertions. Remove -O or PYTHONOPTIMIZE.")
    base = args.source.read_bytes()
    if len(base) != 0x100000:
        parser.error("Expected exactly 1 MiB. Keep your complete backup separate.")
    fw = bytearray(base)

    # 1. Build Bank 11 extension @ B11:5600
    b11_code, b11_set, b11_get = build_bank11_extension()
    print(f"Assembled Bank 11 extension: {len(b11_code)} bytes (Set=0x{b11_set:04X}, Get=0x{b11_get:04X})")
    b11_off = 11 * 0x10000
    assert all(b == 0xFF for b in fw[b11_off + 0x5600 : b11_off + 0x5600 + len(b11_code)])
    fw[b11_off + 0x5600 : b11_off + 0x5600 + len(b11_code)] = b11_code

    # 2. Build Bank 2 stub @ B02:FF00
    b2_code, b2_set, b2_get = build_bank2_stub(b11_set, b11_get)
    print(f"Assembled Bank 2 stub: {len(b2_code)}/256 bytes (Set=0x{b2_set:04X}, Get=0x{b2_get:04X})")
    b2_off = 2 * 0x10000
    assert all(b == 0xFF for b in fw[b2_off + 0xFF00 : b2_off + 0x10000])
    fw[b2_off + 0xFF00 : b2_off + 0xFF00 + len(b2_code)] = b2_code

    # Hook Bank 2 CCASE defaults
    assert fw[b2_off + 0x4801 : b2_off + 0x4803] == b"\x4c\xa8"
    fw[b2_off + 0x4801 : b2_off + 0x4803] = bytes([(b2_set >> 8) & 0xFF, b2_set & 0xFF])
    assert fw[b2_off + 0x6129 : b2_off + 0x612B] == b"\x63\xbd"
    fw[b2_off + 0x6129 : b2_off + 0x612B] = bytes([(b2_get >> 8) & 0xFF, b2_get & 0xFF])

    # 3. Fast Boot / Wake: cut boot splash timer 3000ms (0x0BB8) -> 1200ms (0x04B0) at B01:BC6B
    # (2.5x faster than stock, long enough to enjoy the custom Omarchy boot logo!)
    assert fw[0x1BC6B:0x1BC6F] == bytes.fromhex("7F B8 7E 0B")
    fw[0x1BC6B:0x1BC6F] = bytes.fromhex("7F B0 7E 04")

    # 3b. Custom Omarchy 69x16 Boot Logo at B00:4764..4BC3!
    patch_boot_logo(fw)

    # 4. Patch all 4 EDIDs
    patch_edids(fw)

    # 5. Preserve DisplayPort-OTA Unlock (SETB P3.2)
    for off in (0x00E136, 0x078B78):
        assert fw[off : off + 2] == b"\xc2\xb2"
        fw[off] = 0xD2

    with args.output.open("xb") as out:
        out.write(fw)
    print(f"Wrote {args.output} (SHA256={hashlib.sha256(fw).hexdigest()})")

    # Verify disassembly of Bank 2 stub + Bank 11 extension!
    print("\n=== DISASM B02:FF00 (Bank 2 -> Bank 11 Stub) ===")
    print(disasm_bank(fw, 2, 0xFF00, 15))
    print("\n=== DISASM B11:5600 (first 60 instructions) ===")
    print(disasm_bank(fw, 11, 0x5600, 60))

    changed = [hex(i) for i in range(0, len(base), 4096) if base[i:i+4096] != fw[i:i+4096]]
    print(f"Changed sectors versus source ({len(changed)}): {changed}")


if __name__ == "__main__":
    main()
