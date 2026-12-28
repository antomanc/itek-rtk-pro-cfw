#!/usr/bin/env python3
"""Read relative SDR tone curves with a foreground Android Camera2 RAW probe."""
import argparse
import json
import os
import secrets
import select
import shlex
import subprocess as sp
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from itek_hw import STATE, drm, properties, signal

PACKAGE = "org.itek.rawprobe"
GRAYS = (32, 48, 64, 80, 96, 112, 128, 144, 160, 176, 192, 208, 224, 240)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
PATCHES = {"white": WHITE, "black": BLACK, "R": (255, 0, 0), "G": (0, 255, 0),
           "B": (0, 0, 255), **{str(g): (g,)*3 for g in GRAYS},
           "black2": BLACK, "white2": WHITE}


def analyze(samples):
    """Project mixtures back onto the display's own measured primary vectors."""
    data = np.array([samples[k] for k in PATCHES], dtype=float)
    if data.shape != (len(PATCHES), 3, 3) or not np.isfinite(data).all():
        raise ValueError("Serie incompleta")
    avg = dict(zip(PATCHES, np.median(data, axis=1)))
    dark = (avg["black"] + avg["black2"]) / 2
    white = (avg["white"] + avg["white2"]) / 2 - dark
    if np.min(white) < .035 or np.max(data) > .91:
        raise ValueError("Segnale insufficiente o saturo")
    spread = np.ptp(data, axis=1) / white
    if spread.max() > .035:
        raise ValueError("Letture instabili su " + list(PATCHES)[spread.max(axis=1).argmax()])
    for name, tol in (("white", .035), ("black", .008)):
        if np.max(np.abs(avg[name] - avg[name+"2"]) / white) > tol:
            raise ValueError("Deriva tra inizio e fine su " + name)
    basis = np.column_stack([avg[c] - dark for c in "RGB"])
    if np.linalg.cond(basis) > 15:
        raise ValueError("Primari non distinguibili")
    error = np.max(np.abs(basis.sum(axis=1) / white - 1))
    if error > .08:
        raise ValueError("Primari e bianco incoerenti. Controlla riflessi e contrasto dinamico")
    grays = np.array([avg[str(g)] - dark for g in GRAYS])
    relative = np.linalg.solve(basis, grays.T).T / np.linalg.solve(basis, white)
    if np.min(np.diff(relative, axis=0)) < -.01 or np.min(relative) < -.01 or relative.max() > 1.05:
        raise ValueError("Scala di grigi incoerente")
    x = np.array(GRAYS)/255
    use = (x >= .25) & (x <= .85)
    if np.min(relative[use]) < .003:
        raise ValueError("Mezzitoni troppo scuri")
    lx = np.log(x[use])
    gamma = lx @ np.log(relative[use]) / (lx @ lx)
    return dict(gamma_rgb=gamma.round(3).tolist(),
                gamma_median=round(float(np.median(gamma)), 2),
                max_additivity_error=round(float(error), 4),
                max_repeat_spread=round(float(spread.max()), 4),
                relative_rgb=dict(zip(map(str, GRAYS), relative.round(5).tolist())))


def correction(samples):
    """Half-strength inverse of measured channel responses. Pin black and white."""
    curve = analyze(samples)["relative_rgb"]
    levels = np.array([0, *GRAYS, 255])/255
    response = np.array([[0]*3, *curve.values(), [1]*3])
    if np.min(np.diff(response, axis=0)) <= 0:
        raise ValueError("Risposta non invertibile")
    x = np.arange(256)/255
    inverse = np.column_stack([np.interp(x**2.2, c, levels) for c in response.T])
    # Taper outside measured gray levels. No change at the endpoints.
    weight = .5*np.minimum(1, np.minimum(x*255/32, (1-x)*255/15))
    table = x[:, None] + weight[:, None]*(inverse-x[:, None])
    if np.min(np.diff(table, axis=0)) < 0 or np.abs(table-x[:, None]).max()*255 > 10:
        raise ValueError("Correzione eccessiva o non monotona")
    return table


def export_cube(report, path):
    table = correction(report["samples"])
    with path.open("x") as f:
        f.write("# iTek RAW relative SDR 2.2, half strength, experimental\nLUT_1D_SIZE 256\n")
        np.savetxt(f, table, fmt="%.9f")


def read_cube(path):
    table = np.loadtxt(path, skiprows=2)
    if (table.shape != (256, 3) or not np.isfinite(table).all()
            or np.min(np.diff(table, axis=0)) < 0 or np.any(table[0] != 0)
            or np.any(table[-1] != 1)):
        raise ValueError("LUT iTek RAW non valida")
    return np.rint(table*255).astype(int)


def shell(script, timeout=9):
    return sp.check_output(["adb", "shell", "run-as", PACKAGE, "sh", "-c",
                            shlex.quote(script)], text=True, timeout=timeout).strip()


def ready():
    return shell("if test -f files/ready; then echo ready; fi") == "ready"


def shot(exposure, scan=False):
    token = secrets.token_hex(8)
    result = shell(f"""
        cd files || exit 1
        test -f ready || exit 2
        echo '{token} {exposure}{" scan" if scan else ""}'  > incoming && mv incoming request || exit 3
        i=0
        while [ "$i" -lt 140 ] && [ -f ready ]; do
            if [ -f reply ] && grep -q '^{token} ' reply; then cat reply; exit 0; fi
            sleep 0.05
            i=$((i+1))
        done
        exit 4
    """).split()
    if len(result) != (1034 if scan else 8) or result[0] != token:
        raise ValueError("Risposta sonda non valida")
    if scan:
        return np.array(result[1:4],dtype=np.int64), np.array(result[7:10],dtype=np.int64), np.array(result[10:], dtype=float).reshape(2,512)/128
    _, stamp, iso, actual, r, g, b, clip = result
    return int(stamp), int(iso), int(actual), [float(r), float(g), float(b)], int(clip)


def check_output(global_test):
    info = signal()
    if info.hdr:
        raise RuntimeError("Disattiva HDR per il test SDR")
    fd = os.open("/dev/dri/" + info.path.name.split("-")[0], os.O_RDONLY)
    try:
        if drm.drmSetClientCap(fd, 3, 1):
            raise RuntimeError("DRM atomic properties unavailable")
        active = bool(properties(fd, info.crtc, 0xCCCCCCCC).get("GAMMA_LUT"))
    finally:
        os.close(fd)
    if active and not global_test:
        raise RuntimeError("LUT globale attiva. Usa --global-test oppure ferma la correzione prima della prova")
    if global_test and not active:
        raise RuntimeError("Nessuna LUT globale rilevata")


def show(proc, rgb):
    proc.stdin.write("%d %d %d\n" % rgb)
    proc.stdin.flush()
    if not select.select([proc.stdout], [], [], 5)[0] or proc.stdout.readline() != "ok\n":
        raise RuntimeError("Test interrotto o uscita QHD non univoca")
    time.sleep(.45)
    if proc.poll() is not None or signal().hdr:
        raise RuntimeError("Finestra chiusa o HDR attivo")


def measure(proc, aim_seconds=6, lut=None, global_test=False):
    show(proc, WHITE)
    time.sleep(aim_seconds)
    exposure = 16666667
    for _ in range(45):
        if proc.poll() is not None:
            raise RuntimeError("Finestra chiusa")
        _, iso, actual, values, clip = shot(exposure)
        print("Bianco", iso, actual, values, clip, flush=True)
        peak = max(values)
        if clip < 10 and .27 <= peak <= .77 and values[1] > .8*peak and min(values) >= .055:
            break
        factor = .45 if clip >= 10 else min(3, .52/max(peak, .001))
        if exposure == 100000000 and peak < .10:
            time.sleep(.55)
        exposure = min(100000000, max(200000, round(exposure*factor)))
    else:
        raise ValueError("Esposizione non valida. Punta la camera principale al centro")
    samples, prev, fixed = {}, 0, None
    for name, rgb in PATCHES.items():
        if lut is not None:
            rgb = tuple(lut[list(rgb), range(3)])
        show(proc, rgb)
        check_output(global_test)
        samples[name] = []
        for _ in range(3):
            stamp, iso, actual, values, clip = shot(exposure)
            if proc.poll() is not None:
                raise RuntimeError("Finestra chiusa")
            if stamp <= prev or clip >= 10 or (fixed and fixed != (iso, actual)):
                raise ValueError("Campione duplicato, saturo o esposizione variabile")
            prev, fixed = stamp, (iso, actual)
            samples[name].append(values)
        print(name, np.median(samples[name], axis=0).round(4), flush=True)
    return dict(iso=fixed[0], exposure_ns=fixed[1], samples=samples, result=analyze(samples))


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait", type=int, default=0, help="seconds to wait for the user to arm the probe")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--export", type=Path, metavar="REPORT.json", help="export a half-strength SDR .cube next to a baseline report")
    mode.add_argument("--verify", type=Path, metavar="FILE.cube", help="apply the exported LUT only to the test patches")
    mode.add_argument("--global-test", action="store_true", help="measure active DRM ramps without a second correction")
    args = parser.parse_args()
    if args.export:
        report = json.loads(args.export.read_text())
        if report.get("verified_lut"):
            raise ValueError("Usa una misura iniziale senza LUT")
        output = args.export.with_suffix(".cube")
        export_cube(report, output)
        print(output)
        return
    lut = read_cube(args.verify) if args.verify else None
    until = time.monotonic() + args.wait
    while not ready():
        if time.monotonic() >= until:
            raise RuntimeError("Apri iTek RAW, premi Avvia sonda e consenti la fotocamera")
        time.sleep(1)
    check_output(args.global_test)
    print("Preparazione sonda. Esc interrompe la prova.", flush=True)
    time.sleep(1)
    with sp.Popen([HERE / "build/patches"], stdin=sp.PIPE, stdout=sp.PIPE, text=True) as proc:
        try:
            report = measure(proc, lut=lut, global_test=args.global_test)
            if args.global_test:
                report["verified_lut"] = "DRM"
            if args.verify:
                report["verified_lut"] = args.verify.name
        finally:
            proc.terminate()
            proc.wait()
            try:
                shell("cd files && echo stop > incoming && mv incoming request", timeout=2)
            except sp.SubprocessError:
                pass
    dest = STATE / "raw"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"{time.time_ns()}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print("Gamma SDR indicativa", report["result"]["gamma_median"],
          " / RGB", report["result"]["gamma_rgb"], "\n", path)


if __name__ == "__main__":
    try:
        run()
    except (OSError, RuntimeError, ValueError, sp.SubprocessError, KeyboardInterrupt) as exc:
        sys.exit(f"iTek RAW · {exc or 'Prova annullata'}")
