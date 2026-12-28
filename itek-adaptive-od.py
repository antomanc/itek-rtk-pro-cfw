#!/usr/bin/env python3
"""Track the real scanout cadence on Linux without a compositor session."""

import statistics
import time
from collections import deque

from itek_hw import DDC, adjust, gain, settings, signal


def target_for(s, history, last):
    if not s.vrr:
        return gain(s.hz)
    if len(history) < 3:
        return last
    target = gain(statistics.median(history))
    return last if last is not None and abs(target - last) < 4 else target


def reconcile(s, target, restore_gamma):
    with DDC(s.path) as d:
        cfg = settings()
        current = signal()
        if current.key() != s.key() or current.hdr:
            raise RuntimeError("Signal changed while waiting for DDC")
        panel = d.read(0xAE) / 100
        if (
            s.vrr
            and target is not None
            and 45 <= panel <= s.hz + 3
            and abs(gain(panel) - target) > 12
        ):
            # Discard stale targets during rate transitions, avoiding an extra write.
            return False
        if not s.vrr and abs(panel - s.hz) > 2:
            raise RuntimeError(f"Signal settling ({panel:g} vs {s.hz:g} Hz)")
        updates = {}
        if restore_gamma and not cfg.get("paused", False):
            updates[0xE5] = cfg.get("gamma", 3)
        if (
            cfg.get("auto", True)
            and target is not None
            and not cfg.get("paused", False)
        ):
            target = adjust(target, cfg)
            updates.update({0xE2: 1, 0xE1: target})
        changed = d.apply(updates)
        if 0xE1 in updates:
            if d.read(0xE4) >> 8 != target or d.get_vcp(0xE2)[0] != 0x101:
                raise RuntimeError("Hardware OD inactive or gain mismatch")
        if changed or restore_gamma:
            print(
                f"{s.path.name} {s.hz:g} Hz, panel {panel:g} Hz, VRR={s.vrr}, "
                f"OD={updates.get(0xE1, 'manual')}, gamma={updates.get(0xE5, 'unchanged')}, "
                f"{len(changed)} settings changed",
                flush=True,
            )

    return True


def main():
    history = deque(maxlen=3)
    prev = last = error = None
    deadline = due = next_change = 0
    retry = 1
    while True:
        try:
            s = signal()
            now = time.monotonic()
            if not prev or prev.key() != s.key():
                history.clear()
                last = None
                deadline = now + (0.5 if s.vrr else 1.1)
                if s.hdr:
                    print("HDR metadata active, SDR adjustments suspended", flush=True)
            hz = s.cadence(prev)
            prev = s
            if s.vrr:
                if hz is None:
                    history.clear()
                else:
                    history.append(hz)
            target = target_for(s, history, last)
            initial = deadline != 0
            if (
                not s.hdr
                and now >= deadline
                and (initial or now >= due or (last != target and now >= next_change))
            ):
                if not reconcile(s, target, initial):
                    time.sleep(0.15)
                    continue
                last = target
                deadline = 0
                next_change = time.monotonic() + 1
                due = time.monotonic() + 30
            error = None
            retry = 1
            time.sleep(0.25 if s.vrr else 0.75)
        except (OSError, ValueError, RuntimeError, KeyError) as e:
            if str(e) != error:
                print(f"Waiting: {e}", flush=True)
                error = str(e)
            prev = None
            time.sleep(retry)
            retry = min(8, retry * 2)


if __name__ == "__main__":
    main()
