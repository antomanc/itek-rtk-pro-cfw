"""Read-only DRM telemetry and serialized DDC/CI for the ITMF27T241QHD CFW."""

import ctypes as c
import fcntl
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "itek"
CONFIG = STATE / "control.json"
CURVE = [(60, 35), (120, 55), (144, 68), (165, 78), (200, 88), (240, 98)]


def gain(hz):
    for (a, x), (b, y) in zip(CURVE, CURVE[1:]):
        if hz <= b:
            return round(x + (y - x) * max(0, hz - a) / (b - a))
    return CURVE[-1][1]


def adjust(base, cfg):
    trim = cfg.get("trim", 0)
    if type(trim) != int or not -20 <= trim <= 10:
        raise ValueError("Invalid OD trim")
    return min(100, max(0, base + trim))


def settings():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def save(data, path=CONFIG):
    STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


def find_panel():
    for pattern in ("card*-DP-*", "card*-HDMI-A-*"):
        matches = []
        for path in Path("/sys/class/drm").glob(pattern):
            if (path / "status").read_text().strip() != "connected":
                continue
            edid = (path / "edid").read_bytes()
            if (
                len(edid) >= 128
                and edid[8:12] == bytes.fromhex("5c2d0027")
                and b"ITMF27T241QHD" in edid[:128]
                and sum(edid[:128]) % 256 == 0
            ):
                matches.append(path)
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise RuntimeError(
                f"Expected one connected ITMF27T241QHD on {pattern}, found {len(matches)}"
            )
    raise RuntimeError("Expected one connected ITMF27T241QHD on DP or HDMI, found 0")


class Props(c.Structure):
    _fields_ = [
        ("count", c.c_uint32),
        ("ids", c.POINTER(c.c_uint32)),
        ("values", c.POINTER(c.c_uint64)),
    ]


class Property(c.Structure):
    _fields_ = [("id", c.c_uint32), ("flags", c.c_uint32), ("name", c.c_char * 32)]


class Blob(c.Structure):
    _fields_ = [("id", c.c_uint32), ("length", c.c_uint32), ("data", c.c_void_p)]


drm = c.CDLL("libdrm.so.2")
for name, cls, free in (
    ("ObjectGetProperties", Props, "FreeObjectProperties"),
    ("GetProperty", Property, "FreeProperty"),
    ("GetPropertyBlob", Blob, "FreePropertyBlob"),
):
    getattr(drm, "drmMode" + name).restype = c.POINTER(cls)
    getattr(drm, "drmMode" + free).restype = None


def properties(fd, obj, kind):
    p = drm.drmModeObjectGetProperties(fd, obj, c.c_uint32(kind))
    if not p:
        raise RuntimeError("Unavailable DRM object")
    result = {}
    try:
        for i in range(p.contents.count):
            key = drm.drmModeGetProperty(fd, p.contents.ids[i])
            if key:
                result[key.contents.name.decode()] = p.contents.values[i]
                drm.drmModeFreeProperty(key)
    finally:
        drm.drmModeFreeObjectProperties(p)
    return result


@dataclass(frozen=True)
class Signal:
    path: Path
    crtc: int
    hz: float
    capable: bool
    vrr: bool
    hdr: bool
    max_bpc: int
    frame: int
    ns: int

    def cadence(self, prev):
        if not prev or self.key() != prev.key() or not prev.ns:
            return None
        dt = self.ns - prev.ns
        if not 50_000_000 <= dt <= 2_000_000_000:
            return None
        hz = (self.frame - prev.frame) * 1e9 / dt
        return hz if 40 <= hz <= self.hz + 2 else None

    def key(self):
        return self.path, self.crtc, self.hz, self.vrr, self.hdr


def hdr_eotf(raw):
    # DRM hdr_output_metadata begins with u32 metadata_type then u8 EOTF.
    # Hyprland may retain a nonzero ID for an all-zero SDR blob.
    if len(raw) < 6 or raw[:4] != bytes(4):
        raise RuntimeError("Unknown DRM output metadata")
    return raw[4]


def read_eotf(fd, ident):
    if not ident:
        return 0
    p = drm.drmModeGetPropertyBlob(fd, ident)
    if not p:
        raise RuntimeError("HDR metadata changed")
    try:
        return hdr_eotf(c.string_at(p.contents.data, p.contents.length))
    finally:
        drm.drmModeFreePropertyBlob(p)


def signal(path=None, sample=False):
    path = path or find_panel()
    fd = os.open("/dev/dri/" + path.name.split("-")[0], os.O_RDONLY)
    try:
        if drm.drmSetClientCap(fd, 3, 1):
            raise RuntimeError("DRM atomic properties unavailable")
        conn = properties(fd, int((path / "connector_id").read_text()), 0xC0C0C0C0)
        crtc = conn["CRTC_ID"]
        if not crtc or conn["DPMS"] != 0:
            raise RuntimeError("Display asleep")
        props = properties(fd, crtc, 0xCCCCCCCC)
        if not props["ACTIVE"]:
            raise RuntimeError("Display inactive")
        blob = drm.drmModeGetPropertyBlob(fd, props["MODE_ID"])
        if not blob:
            raise RuntimeError("No current display mode")
        try:
            import struct

            clock, *timings = struct.unpack_from(
                "=I10H", c.string_at(blob.contents.data, blob.contents.length)
            )
            hz = round(clock * 1000 / (timings[3] * timings[8]), 3)
        finally:
            drm.drmModeFreePropertyBlob(blob)
        vrr = bool(props.get("VRR_ENABLED") and conn.get("vrr_capable"))
        seq, ns = c.c_uint64(), c.c_uint64()
        if sample or vrr:
            if drm.drmCrtcGetSequence(fd, crtc, c.byref(seq), c.byref(ns)):
                ns.value = 0
        return Signal(
            path,
            crtc,
            hz,
            bool(conn.get("vrr_capable")),
            vrr,
            bool(read_eotf(fd, conn["HDR_OUTPUT_METADATA"])),
            conn["max bpc"],
            seq.value,
            ns.value,
        )
    finally:
        os.close(fd)


class DDC:
    def __init__(self, path=None):
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = (STATE / "bus.lock").open("a")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.fd = None
        try:
            self.path = find_panel()
            if path and self.path != path:
                raise RuntimeError("DP connector changed")
            buses = list(self.path.glob("i2c-*"))
            if len(buses) == 1:
                self.bus = "/dev/" + buses[0].name
            elif (self.path / "ddc").exists():
                self.bus = "/dev/" + (self.path / "ddc").resolve().name
            else:
                raise RuntimeError("Ambiguous or missing DDC adapter")
            self.fd = os.open(self.bus, os.O_RDWR)
            fcntl.ioctl(self.fd, 0x0703, 0x37)
            if (
                self.get_vcp(0xE0)[0] not in (0x0200, 0x0201, 0x0300, 0x0400, 0x0500)
                or self.get_vcp(0xEF)[0] & 0x7FF != 0x7FF
            ):
                raise RuntimeError("Unrecognized CFW signature")
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.lock.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @staticmethod
    def checksum(data, seed):
        for b in data:
            seed ^= b
        return seed

    def send(self, data):
        pkt = bytes([*data, self.checksum(data, 0x6E)])
        if os.write(self.fd, pkt) != len(pkt):
            raise RuntimeError("Short DDC write")
        time.sleep(0.08)

    def set_vcp(self, vcp, value):
        self.send([0x51, 0x84, 3, vcp, value >> 8, value & 255])

    def get_vcp(self, vcp):
        for attempt in range(5):
            try:
                self.send([0x51, 0x82, 1, vcp])
                rep = os.read(self.fd, 12)
                if (
                    len(rep) >= 11
                    and rep[:5] == bytes([0x6E, 0x88, 2, 0, vcp])
                    and self.checksum(rep[:11], 0x50) == 0
                ):
                    return int.from_bytes(rep[8:10], "big"), int.from_bytes(
                        rep[6:8], "big"
                    )
                raise RuntimeError(f"Invalid DDC reply for 0x{vcp:02X}: {rep.hex()}")
            except (OSError, RuntimeError):
                if attempt == 4:
                    raise
                time.sleep(0.12)

    def read(self, code):
        val = self.get_vcp(code)[0]
        return val & 1 if code == 0xE2 else val

    def apply(self, values):
        # Snapshot before writing. Profile changes may reset later controls.
        old = {k: self.read(k) for k in values}
        changed = []
        try:
            for k, v in values.items():
                if (self.read(k) if changed else old[k]) != v:
                    changed.append(k)
                    self.set_vcp(k, v)
            if changed:
                for k, v in values.items():
                    if self.read(k) != v:
                        raise RuntimeError(f"Readback failed for 0x{k:02X}")
        except BaseException:
            if changed:
                for k, v in old.items():
                    try:
                        if self.read(k) != v:
                            self.set_vcp(k, v)
                    except (OSError, RuntimeError):
                        pass
            raise
        return changed
