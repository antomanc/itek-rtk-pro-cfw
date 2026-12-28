"""Offline selector for the exact local v2 Omarchy image. No device I/O."""

import argparse
import hashlib
from pathlib import Path

from build_cfw import Asm8051

BASE = "d20c0e0af603c6feeec6c582889540832e89990ad57ad47fe06bc9744f786250"
HOOK = 0x4F2EA
START = 0x4FF00
# Upper exclusive bounds in tenths of Hz. VCP AE multiplies the same word by 10.
STEPS = [
    (470, None),
    (750, 35),
    (1300, 55),
    (1550, 68),
    (1850, 78),
    (2200, 88),
    (2420, 98),
]


def selector():
    a = Asm8051(START & 0xFFFF)
    # The original call writes A to generic pointer R3:R2:R1 + 1 via C089.
    # Only intercept the two known initialization buffers, never the C99B
    # slider / DDC route. No new stack frame, scratch RAM or peripheral writes.
    for mov, expected in [(0xEB, 1), (0xEA, 0xC9)]:
        a.emit(mov)
        a.cjne_a_imm(expected, "original")
    a.emit(0xE9)
    a.cjne_a_imm(0xA0, "other")
    a.sjmp("pointer")
    a.label("other")
    a.cjne_a_imm(0xA8, "original")
    a.label("pointer")
    # B03:F50C selects CFA0 + region*33h. Limit to the primary region.
    a.mov_dptr(0xCF9D)
    for i, expected in enumerate((1, 0xCF, 0xA0)):
        if i:
            a.emit(0xA3)
        a.movx_a_dptr()
        a.cjne_a_imm(expected, "original")
    a.sjmp("compare")
    a.label("original")
    a.mov_dptr(0xCC80)
    a.movx_a_dptr()
    a.ljmp(0xC089)
    a.label("compare")
    for limit, value in STEPS:
        a.clr_c()
        a.mov_dptr(0xCFAD)
        a.movx_a_dptr()
        a.emit(0x94, limit & 255)  # SUBB A,#low
        a.mov_dptr(0xCFAC)
        a.movx_a_dptr()
        a.emit(0x94, limit >> 8)
        a.jnc(f"next{limit}")
        if value is None:
            a.ljmp("original")
        else:
            a.mov_a_imm(value)
            a.ljmp(0xC089)
        a.label(f"next{limit}")
    a.ljmp("original")
    return a.assemble()


def patch(base):
    if hashlib.sha256(base).hexdigest() != BASE or len(base) != 1048576:
        raise ValueError(
            "Wrong baseline. Only the exact v2 Omarchy image is supported."
        )
    code = selector()
    if base[HOOK - 4 : HOOK + 6] != bytes.fromhex("90 cc 80 e0 12 c0 89 12 1b 88"):
        raise ValueError("OD loader changed")
    if len(code) > 224 or base[START : START + 256] != b"\xff" * 256:
        raise ValueError("No matching erased area")
    image = bytearray(base)
    image[HOOK : HOOK + 3] = bytes.fromhex("12 ff 00")
    image[START : START + len(code)] = code
    diffs = [
        n
        for n in range(0, len(base), 4096)
        if base[n : n + 4096] != image[n : n + 4096]
    ]
    if diffs != [0x4F000]:
        raise ValueError("Unexpected diff")
    return bytes(image)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    image = patch(args.base.read_bytes())
    with args.output.open("xb") as out:
        out.write(image)
    print(
        f"Selector {len(selector())} bytes; sector 0x4f000; SHA256 {hashlib.sha256(image).hexdigest()}"
    )
