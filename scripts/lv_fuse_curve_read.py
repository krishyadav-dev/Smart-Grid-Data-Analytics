"""
Read pre-arcing times from the Siemens 3NA India catalogue time-current charts (raster images).

Phase 3 gate addendum (owner decision 2026-12-01, item 1).  The charts have no text layer, so the curve of the
HIGHEST rating on a chart (the top curve at any current) is traced from the page raster:

1. Calibration.  The page is rendered at ``DPI``.  Approximate decade positions (``x_dec``/``y_dec``, measured
   once on a 160 dpi render from the printed tick labels) are snapped to the nearest full-length grid line
   (within ``SNAP_PX``); a log-linear map is fitted to the snapped decades and its residuals are reported.
2. Tracing.  Speckle is removed by a 3 x 3 binary opening and every detected grid line is masked.  From the topmost
   curve at ``seed_a`` (the highest rating) the trace is followed column by column in both directions, taking the
   ink run nearest the previous row and only runs consistent with a monotone decreasing curve; the search window
   grows across gaps (grid crossings, the printed label).  Readings between traced columns are interpolated and
   the bridged width is reported.
3. Validity.  A reading is used only if it is inside the chart (>= 1 ms), bridged over <= ``MAX_BRIDGE_COLS``
   columns and outside the chart's ``label_zone_a`` (where the trace crosses the curve's own label; set from the
   eye check).  Users bound times monotonically from the valid readings (see ``lv_overlay_gate.Link``).
4. Check.  An image with a marker at every reading is written for an eye check against the page image.  Cross-checks
   done 2026-12-01: 250 A reads 4.5 ms at 7.5 kA (manual table: 4 ms at 7.58 kA); 400 A reads 3.9 ms at 13 kA
   (table: 4 ms at 13.0 kA); all readings lie inside the IS 13703-1:1993 Table III gates.

Charts (``docs/References/LV network/Siemens 3NA HRC DIN fuse catalogue.pdf``; y axis "Pre-arcing time (sec)"):
  PDF p. 9: 3NA7 1, size 1, gG, 50-250 A; top curve 250 A.
  PDF p. 10: 3NA7 2, size 2, gG, 315-400 A; top curve 400 A.
These are representative IS 13703 gG links [our choice; owner decision 2026-12-01]; BSES names no make.

Usage:  venv\\Scripts\\python scripts\\lv_fuse_curve_read.py [--png-dir DIR] [--json OUT]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "docs" / "References" / "LV network" / "Siemens 3NA HRC DIN fuse catalogue.pdf"
DPI = 300
DARK = 150                      # grey level below which a pixel is ink (background about 210)
SNAP_PX = 25
OPEN_K = 3
MAX_STEP_PX = 6                # largest row change per column on a traced curve (window grows across gaps)
REF_DPI = 160
CHARTS = {
    # label_zone_a: current range where the trace crosses the curve's printed label (set from the eye check of the
    # marker image, 2026-12-01); readings there are invalid and the monotone bound from below is used instead.
    250: {"page": 9, "seed_a": 4000, "label_zone_a": (2750, 3150),
          "x_dec": {1: 487, 2: 708, 3: 928, 4: 1148}, "y_dec": {4: 328, 0: 766, -3: 1095}},
    400: {"page": 10, "seed_a": 3000, "label_zone_a": (5050, 6900),
          "x_dec": {2: 553, 3: 774, 4: 995}, "y_dec": {4: 335, 0: 775, -3: 1105}},
}
MAX_BRIDGE_COLS = 10            # a reading interpolated across a wider gap is not used
T_MIN_S = 1e-3                  # bottom of the charts
CURRENTS_A = [2000, 2200, 2400, 2600, 2800, 3000, 3100, 3200, 3300, 3500, 3700, 3900, 4000, 4200, 4500, 4800, 5000, 5300, 5500, 6000, 6500, 7000,
              7500, 8000, 8500, 9000, 10000, 11000, 12000, 13000, 14000]


def render(page: int) -> np.ndarray:
    import pymupdf
    doc = pymupdf.open(str(PDF))
    pix = doc[page - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).astype(float)


def line_positions(dark: np.ndarray, axis: int) -> np.ndarray:
    """Pixel indices of long straight lines: columns (axis=0) or rows (axis=1) with a long ink run."""
    prof = dark.mean(axis=axis)
    return np.flatnonzero(prof > 0.5 * prof.max())


def snap_fit(approx: dict, lines: np.ndarray) -> tuple[float, float, list[float]]:
    """Fit pixel = a + b * decade on the approximate decade positions snapped to the nearest line."""
    s = DPI / REF_DPI
    dec, px = [], []
    for d, p in approx.items():
        p = p * s
        near = lines[np.abs(lines - p) <= SNAP_PX]
        if len(near):
            dec.append(d)
            px.append(float(near[np.argmin(np.abs(near - p))]))
    if len(dec) < 2:
        raise RuntimeError("calibration failed: fewer than two decade lines found")
    b, a = np.polyfit(dec, px, 1)
    resid = [float(p - (a + b * d)) for d, p in zip(dec, px)]
    return float(a), float(b), resid


def opened(dark: np.ndarray, k: int) -> np.ndarray:
    """Binary opening with a k x k square (erosion then dilation), numpy only."""
    from numpy.lib.stride_tricks import sliding_window_view
    pad = k // 2
    p = np.pad(dark, pad, constant_values=False)
    ero = sliding_window_view(p, (k, k)).all(axis=(2, 3))
    p2 = np.pad(ero, pad, constant_values=False)
    return sliding_window_view(p2, (k, k)).any(axis=(2, 3))


def runs(col: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def read_chart(rating: int, png_dir: Path | None = None) -> dict:
    c = CHARTS[rating]
    img = render(c["page"])
    dark = img < DARK
    s = DPI / REF_DPI
    # restrict line search to the chart area around the approximate frame
    r0, r1 = int(min(c["y_dec"].values()) * s) - 30, int(max(c["y_dec"].values()) * s) + 30
    c0, c1 = int(min(c["x_dec"].values()) * s) - 300, int(max(c["x_dec"].values()) * s) + 300
    area = np.zeros_like(dark)
    area[r0:r1, c0:c1] = dark[r0:r1, c0:c1]
    ax, bx, rx = snap_fit(c["x_dec"], line_positions(area[r0:r1], axis=0))
    ay, by, ry = snap_fit(c["y_dec"], line_positions(area[:, c0:c1], axis=1))
    to_col = lambda i: ax + bx * math.log10(i)
    to_t = lambda row: 10 ** ((row - ay) / by)
    curves = opened(area, OPEN_K)
    # remove the grid: every long straight row and column line (the curves cross them in a few pixels)
    for r in line_positions(area[:, c0:c1], axis=1):
        curves[max(r - 2, 0):r + 3, :] = False
    for k in line_positions(area[r0:r1], axis=0):
        curves[:, max(k - 2, 0):k + 3] = False
    # trace from the seed in both directions, following the run nearest the previous row; the search
    # window grows across gaps (grid crossings, the printed label)
    col0 = int(round(to_col(c["seed_a"])))
    for off in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6):      # step off a masked grid column
        seed_runs = runs(curves[r0:r1, col0 + off])
        if seed_runs:
            col0 += off
            break
    else:
        raise RuntimeError("no curve near the seed current")
    row0 = r0 + (seed_runs[0][0] + seed_runs[0][1] - 1) / 2          # topmost run = highest rating
    traced: dict[int, float] = {col0: row0}
    for step, stop in ((1, int(round(to_col(max(CURRENTS_A)))) + 1), (-1, int(round(to_col(min(CURRENTS_A)))) - 1)):
        row, last = row0, col0
        for col in range(col0 + step, stop, step):
            if not c0 < col < c1 - 1:
                break
            win = MAX_STEP_PX * (abs(col - last))
            cand = [r0 + (a + b - 1) / 2 for a, b in runs(curves[r0:r1, col])]
            # monotone decreasing curve: going right the row rises (time falls), going left it falls
            cand = [r for r in cand if -2 <= step * (r - row) <= win]
            if cand:
                row = min(cand, key=lambda r: abs(r - row))
                traced[col], last = row, col
    cols = np.array(sorted(traced))
    rows_t = np.array([traced[k] for k in cols])
    out, gaps = {}, {}
    for i in sorted(CURRENTS_A):
        x = to_col(i)
        if not cols[0] <= x <= cols[-1]:
            out[i] = None
            continue
        j = int(np.searchsorted(cols, x))
        gap = 0 if cols[min(j, len(cols) - 1)] == round(x) else int(cols[j] - cols[j - 1])
        out[i] = float(to_t(np.interp(x, cols, rows_t)))
        gaps[i] = gap                     # columns bridged by interpolation (0 = read directly)
    if png_dir is not None:
        import pymupdf
        im = img.copy()
        for i, t in out.items():
            if t is None:
                continue
            x = int(round(to_col(i)))
            y = int(round(ay + by * math.log10(t)))
            im[y - 9:y + 10, x - 9:x - 6] = 0
            im[y - 9:y + 10, x + 7:x + 10] = 0
            im[y - 9:y - 6, x - 9:x + 10] = 0
            im[y + 7:y + 10, x - 9:x + 10] = 0
        crop = np.ascontiguousarray(im[r0:r1, c0:c1].astype(np.uint8))
        pymupdf.Pixmap(pymupdf.csGRAY, crop.shape[1], crop.shape[0], crop.tobytes(), 0).save(
            str(png_dir / f"fuse_{rating}A_read.png"))
    lz = c["label_zone_a"]
    valid = {i: (t is not None and gaps.get(i, 99) <= MAX_BRIDGE_COLS and t >= T_MIN_S
                 and not lz[0] <= i <= lz[1]) for i, t in out.items()}
    return {"pdf_page": c["page"], "dpi": DPI, "calibration_residual_px": {"x": rx, "y": ry},
            "px_per_decade": {"x": bx, "y": by}, "pre_arcing_s": out,
            "bridged_columns": gaps, "valid": valid, "label_zone_a": list(lz)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--png-dir", default=None)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    res = {r: read_chart(r, Path(a.png_dir) if a.png_dir else None) for r in CHARTS}
    txt = json.dumps(res, indent=1)
    if a.json:
        Path(a.json).write_text(txt, encoding="utf-8")
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
