"""Offline behavior checks. No I2C or GPU access."""

import runpy
import unittest
from pathlib import Path

from itek_hw import DDC, Signal, gain
from native_od import patch, selector

ROOT = Path(__file__).resolve().parent
daemon = runpy.run_path(str(ROOT / "itek-adaptive-od.py"))
cli = runpy.run_path(str(ROOT / "itek-ctl"))
CODE = selector()


def execute(word, dest=0x1C9A0, ptr=0x1CFA0, slider=72):
    """Run only the subset of 8051 used by the selector, up to original C089."""
    ram = {
        0xCF9D: ptr >> 16,
        0xCF9E: ptr >> 8 & 255,
        0xCF9F: ptr & 255,
        0xCC80: slider,
        0xCFAC: word >> 8,
        0xCFAD: word & 255,
    }
    reg = {0xE9: dest & 255, 0xEA: dest >> 8 & 255, 0xEB: dest >> 16}
    pc = 0
    a = slider
    carry = 1
    dptr = 0xCC80
    for _ in range(120):
        if not 0 <= pc < len(CODE):
            raise AssertionError("Jump outside code")
        op = CODE[pc]
        pc += 1
        if op in reg:
            a = reg[op]
        elif op == 0x90:
            dptr = CODE[pc] * 256 + CODE[pc + 1]
            pc += 2
        elif op == 0xE0:
            a = ram[dptr]
        elif op == 0xA3:
            dptr += 1
        elif op == 0xC3:
            carry = 0
        elif op == 0x94:
            a -= CODE[pc] + carry
            carry = int(a < 0)
            a &= 255
            pc += 1
        elif op == 0x74:
            a = CODE[pc]
            pc += 1
        elif op in (0x80, 0x50, 0xB4):
            take = op == 0x80 or (op == 0x50 and not carry)
            if op == 0xB4:
                carry = int(a < CODE[pc])
                take = a != CODE[pc]
                pc += 1
            rel = CODE[pc]
            pc += 1
            if take:
                pc += rel - 256 if rel >= 128 else rel
        elif op == 2:
            address = CODE[pc] * 256 + CODE[pc + 1]
            if address == 0xC089:
                return a
            pc = address - 0xFF00
        else:
            raise AssertionError(f"Unexpected opcode {op:x}")
    raise AssertionError("selector did not terminate")


class Tests(unittest.TestCase):
    def test_all_native_inputs(self):
        for word in range(65536):
            expected = (
                72
                if word < 470 or word >= 2420
                else 35
                if word < 750
                else 55
                if word < 1300
                else 68
                if word < 1550
                else 78
                if word < 1850
                else 88
                if word < 2200
                else 98
            )
            self.assertEqual(execute(word), expected, word)
        for word in range(470, 2420):
            self.assertEqual(execute(word, 0x1C9A8), execute(word))

    def test_manual_bypass(self):
        for value in range(128):
            self.assertEqual(execute(2400, dest=0x1C99B, slider=value), value)
            for ptr in (0x1CFD3, 0, 0x1DDA0, 0x2CFA0):
                self.assertEqual(execute(900, ptr=ptr, slider=value), value)
        for dest in (0x1D0A8, 0x2C9A0, 0x1C9A7):
            self.assertEqual(execute(900, dest), 72)
        with self.assertRaises(ValueError):
            patch(bytes(1048576))

    def test_cadence(self):
        def sample(n, t, vrr=True):
            return Signal(Path("dp"), 1, 240, True, vrr, False, 10, n, t)

        first = sample(100, 1000000000)
        self.assertEqual(sample(145, 1500000000).cadence(first), 90)
        self.assertIsNone(sample(145, 1500000000, False).cadence(first))
        self.assertIsNone(sample(1, 1500000000).cadence(first))
        self.assertIsNone(sample(500, 1500000000).cadence(first))
        target = daemon["target_for"]
        self.assertEqual(target(first, [90, 90, 230], 98), 45)
        self.assertEqual(target(first, [89, 90, 91], 46), 46)
        self.assertEqual(target(first, [], None), None)
        self.assertEqual(target(sample(0, 0, False), [], 45), 98)
        self.assertEqual(
            [gain(i) for i in [48, 60, 120, 144, 165, 200, 240]],
            [35, 35, 55, 68, 78, 88, 98],
        )

    def test_snapshot(self):
        p = cli["profile"]("night", 144, True)
        self.assertEqual(cli["restore"]({hex(k): v for k, v in p.items()}), p)
        self.assertEqual(p[0xE1], 68)
        p[0x10] = 101
        with self.assertRaises(ValueError):
            cli["restore"]({hex(k): v for k, v in p.items()})

    def test_rollback(self):
        class Fake:
            values = {1: 5, 2: 2}

            def read(self, k):
                return self.values[k]

            def set_vcp(self, k, v):
                if k == 1:
                    self.values[k] = v

        d = Fake()
        with self.assertRaises(RuntimeError):
            DDC.apply(d, {1: 4, 2: 8})
        self.assertEqual(d.values, {1: 5, 2: 2})
        self.assertEqual(DDC.apply(d, {1: 5}), [])

    def test_hdr(self):
        from itek_hw import hdr_eotf

        self.assertEqual(hdr_eotf(bytes(32)), 0)
        self.assertEqual(hdr_eotf(bytes(4) + bytes([2, 0]) + bytes(26)), 2)
        with self.assertRaises(RuntimeError):
            hdr_eotf(bytes(4))

    def test_optical(self):
        from optical_probe.analyze import measure

        rows = [
            (25 * i, 500 + min(1000, max(0, (i - 200) * 10)), int(i >= 100))
            for i in range(500)
        ]
        self.assertEqual(measure(rows)["10_to_90_ms"], 2)
        self.assertEqual(measure(rows)["trigger_to_10_ms"], 2.75)
        self.assertEqual(
            measure([(t, 3000 - y, k) for t, y, k in rows])["10_to_90_ms"], 2
        )
        with self.assertRaises(ValueError):
            measure([(t, 100, k) for t, _, k in rows])

    def test_trim(self):
        from itek_hw import adjust

        self.assertEqual(adjust(98, {"trim": 10}), 100)
        self.assertEqual(adjust(68, {"trim": -6}), 62)
        with self.assertRaises(ValueError):
            adjust(68, {"trim": 200})

    def test_live_policy_with_fake_panel(self):
        from unittest.mock import patch as mock
        from dataclasses import replace
        from contextlib import nullcontext

        class Panel:
            panel_hz = 90
            values = {0xE1: 98, 0xE2: 1, 0xE5: 0}

            def read(self, k):
                if k == 0xE4:
                    return self.values[0xE1] << 8
                if k == 0xAE:
                    return int(100 * self.panel_hz)
                return self.values[k]

            def get_vcp(self, k):
                return (0x101, 0x101)

            def set_vcp(self, k, val):
                self.values[k] = val

            apply = DDC.apply

        panel = Panel()
        s = Signal(Path("dp"), 1, 240, True, True, False, 10, 100, 1000000000)
        cfg = {}
        reconcile = daemon["reconcile"]
        with mock.dict(
            reconcile.__globals__,
            {
                "DDC": lambda path: nullcontext(panel),
                "signal": lambda: s,
                "settings": lambda: cfg,
            },
        ):
            for hz, expected in [(90, 45), (180, 82), (120, 55)]:
                panel.panel_hz = hz
                self.assertTrue(reconcile(s, gain(hz), True))
                self.assertEqual(panel.values[0xE1], expected)
                self.assertEqual(panel.values[0xE5], 3)
            self.assertFalse(reconcile(s, 98, False))
            cfg["paused"] = True
            panel.panel_hz = 240
            reconcile(s, 98, True)
            self.assertEqual(panel.values[0xE1], 55)
            s = replace(s, hdr=True)
            with self.assertRaises(RuntimeError):
                reconcile(s, 98, True)

    def test_checksum(self):
        self.assertEqual(DDC.checksum(bytes.fromhex("6e880200e000ffff020056"), 0x50), 0)


if __name__ == "__main__":
    unittest.main()
