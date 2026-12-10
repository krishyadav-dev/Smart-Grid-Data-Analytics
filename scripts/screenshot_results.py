r"""Screenshots of every Results page of the Layer 4 dashboard, with headless Edge / Chrome over the
DevTools protocol (``scripts/cdp_min.py``, as in Phase 5).

The Results body scrolls inside its own container (``.rs-body``), so the viewport is grown to that
container's full height before the capture.

PowerShell (API serving the built web app on port 8100)::

    venv\Scripts\python scripts\screenshot_results.py --base http://127.0.0.1:8100/ --out results\final\dashboard_v2
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cdp_min  # noqa: E402

SECTIONS = ["overview", "faults", "lv", "theft", "thermal", "pq", "platform", "system", "trigger"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8100/")
    ap.add_argument("--out", default=str(ROOT / "results" / "final" / "dashboard_v2"))
    ap.add_argument("--width", type=int, default=1500)
    ap.add_argument("--wait", type=float, default=8.0)
    ap.add_argument("--sections", nargs="*", default=SECTIONS)
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report = []
    for sec in args.sections:
        with cdp_min.Page(args.width, 1000) as pg:
            pg.goto(f"{args.base}#/results/{sec}", args.wait)
            h = int(pg.evaluate("(()=>{const b=document.querySelector('.rs-body');"
                                "return b?Math.max(b.scrollHeight,1000):document.documentElement.scrollHeight})()") or 1000)
            h = min(h + 8, 16000)
            pg.call("Emulation.setDeviceMetricsOverride", width=args.width, height=h, deviceScaleFactor=1, mobile=False)
            time.sleep(2.0)
            errors = pg.evaluate("Array.from(document.querySelectorAll('.empty')).map(e=>e.textContent.slice(0,160))")
            path = out / f"results_{sec}.png"
            pg.screenshot(path, full_page=False)
            report.append({"section": sec, "file": str(path.relative_to(ROOT)), "height": h, "notices": errors})
            print(json.dumps(report[-1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
