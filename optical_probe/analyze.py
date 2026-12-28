"""Estimate a single clean transition from linear sensor samples in a CSV file."""

import argparse
import csv
from statistics import median


def measure(rows):
    if len(rows) < 100:
        raise ValueError("Too few samples")
    ts, adc, trigger = zip(*rows)
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    if min(gaps) <= 0 or max(gaps) > max(200, 5 * median(gaps)):
        raise ValueError("Missing or non-monotonic samples")
    if min(adc) <= 0 or max(adc) >= 4095:
        raise ValueError("ADC clipping")
    count = len(rows) // 10
    base, end = median(adc[:count]), median(adc[-count:])
    delta = end - base
    if abs(delta) < 100:
        raise ValueError("Insufficient optical contrast")
    levels = [(x - base) / delta for x in adc]
    for part in (levels[:count], levels[-count:]):
        if max(part) - min(part) > 0.08:
            raise ValueError("Unstable reference, check flicker or sensor")

    def crossing(threshold):
        for i in range(count, len(rows) - count - 2):
            if levels[i - 1] < threshold <= min(levels[i : i + 3]):
                return i
        raise ValueError("No sustained transition")

    i, j = crossing(0.1), crossing(0.9)
    if i >= j or min(levels[j:]) < 0.5:
        raise ValueError("Multiple edges or under-sampled transition")
    result = {
        "sample_period_us": median(gaps),
        "10_to_90_ms": (ts[j] - ts[i]) / 1000,
        "overshoot_percent": max(0, max(levels[j:]) - 1) * 100,
    }
    if not trigger[0] and 1 in trigger[:i]:
        result["trigger_to_10_ms"] = (ts[i] - ts[trigger.index(1)]) / 1000
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv")
    args = p.parse_args()
    with open(args.csv) as f:
        rows = [
            tuple(map(int, row))
            for row in csv.reader(f)
            if row and row[0] not in ("us", "END")
        ]
    print(measure(rows))
