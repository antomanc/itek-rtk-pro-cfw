"""Load a measured 1D .cube only on the enrolled iTek panel in SDR."""
import argparse
import hashlib
import math
import os
from pathlib import Path
import struct
import subprocess
import time

from itek_hw import STATE, c, drm, find_panel, properties, signal

HERE = Path(__file__).resolve().parent
PROFILE = STATE / "sdr.cube"
PANEL = STATE / "sdr.panel"


def parse(text):
    rows = [s.strip() for s in text.splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if len(rows) != 257 or rows[0] != "LUT_1D_SIZE 256":
        raise ValueError("Expected an iTek RAW 256-entry 1D LUT")
    values = []
    for i, line in enumerate(rows[1:]):
        row = tuple(map(float, line.split()))
        if len(row) != 3 or any(not math.isfinite(v) or not 0 <= v <= 1 or
                                abs(v * 255 - i) > 10 for v in row):
            raise ValueError("Unsafe channel value")
        if i in (0, 255) and any(v != i / 255 for v in row):
            raise ValueError("Black and white must be preserved")
        if i and any(a > b for a, b in zip(values[-1], row)):
            raise ValueError("Non-monotone LUT")
        values.append(row)
    return [tuple(round(x * 65535) for x in row) for row in values]


def identity(path):
    return hashlib.sha256((path / "edid").read_bytes()[:128]).hexdigest()


def target(info, expected):
    if info.hdr or identity(info.path) != expected:
        return None
    return info.path.name.split("-", 1)[1], info.crtc


def readback(info, lut):
    fd = os.open("/dev/dri/" + info.path.name.split("-")[0], os.O_RDONLY)
    try:
        drm.drmSetClientCap(fd, 3, 1)
        blob_id = properties(fd, info.crtc, 0xCCCCCCCC).get("GAMMA_LUT", 0)
        if not blob_id:
            return "no DRM gamma table"
        blob = drm.drmModeGetPropertyBlob(fd, blob_id)
        if not blob:
            raise RuntimeError("Gamma table changed")
        try:
            raw = c.string_at(blob.contents.data, blob.contents.length)
        finally:
            drm.drmModeFreePropertyBlob(blob)
    finally:
        os.close(fd)
    n = len(raw) // 8
    if n < 2:
        raise RuntimeError("Invalid DRM ramp length")
    error = 0
    for i, row in enumerate(struct.iter_unpack("=4H", raw)):
        pos = 255 * i / (n - 1)
        k = min(254, int(pos))
        for a, b, v in zip(lut[k], lut[k+1], row):
            error = max(error, abs(round(a + (pos - k) * (b - a)) - v))
    return f"{n} DRM entries, maximum difference {error}/65535"


def run(lut, expected):
    data = b"".join(struct.pack("=3H", *row) for row in lut)
    current = child = None
    try:
        while True:
            try:
                wanted = target(signal(), expected)
            except (OSError, RuntimeError):
                wanted = None
            if child and child.poll() is not None:
                raise RuntimeError("Wayland gamma client disconnected")
            if wanted != current:
                if child:
                    child.terminate()
                    child.wait()
                    child = None
                if wanted:
                    child = subprocess.Popen([HERE / "itek-gamma", wanted[0]], stdin=subprocess.PIPE)
                    with child.stdin:
                        child.stdin.write(data)
                else:
                    print("Released gamma control for HDR or inactive panel")
                current = wanted
            time.sleep(.5 if child else 1)
    finally:
        if child:
            child.terminate()
            child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["enroll", "run", "status"])
    parser.add_argument("cube", nargs="?", type=Path)
    args = parser.parse_args()
    if args.action == "enroll":
        if not args.cube:
            parser.error("Provide the verified .cube file")
        text = args.cube.read_text()
        parse(text)
        key = identity(find_panel())
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        for path, content in ((PROFILE, text), (PANEL, key)):
            tmp = path.with_suffix(".tmp")
            tmp.write_text(content)
            tmp.replace(path)
        return
    lut = parse(PROFILE.read_text())
    expected = PANEL.read_text().strip()
    if args.action == "run":
        run(lut, expected)
    else:
        info = signal()
        print(info.path.name, "HDR" if info.hdr else "SDR",
              "eligible" if target(info, expected) else "excluded", readback(info, lut))


if __name__ == "__main__":
    main()
