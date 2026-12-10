r"""Screenshots of the running stub with headless Edge / Chrome over the DevTools protocol (``scripts/cdp_min.py``).

The page keeps a server-sent-events connection open, so the browser's own ``--screenshot`` (which waits for the network
to go idle) never returns; this script loads the page, lets it run for ``--wait`` seconds and captures it.

PowerShell::

    venv\Scripts\python scripts\screenshot_stub.py --url http://127.0.0.1:8080/ --out results\final\phase5\stub_full.png
    venv\Scripts\python scripts\screenshot_stub.py --url "http://127.0.0.1:8080/?theft=stage5" --out x.png --width 1500
    venv\Scripts\python scripts\screenshot_stub.py --url http://127.0.0.1:8080/ --out header.png --viewport-only --height 520
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cdp_min  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8080/")
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=1500)
    ap.add_argument("--height", type=int, default=1000, help="viewport height (the full page is captured unless --viewport-only)")
    ap.add_argument("--wait", type=float, default=8.0, help="seconds to let the page run before the capture")
    ap.add_argument("--viewport-only", action="store_true")
    args = ap.parse_args(argv)
    with cdp_min.Page(args.width, args.height) as pg:
        pg.goto(args.url, args.wait)
        state = {"data": pg.dataset(), "pill": pg.text("#hdr-stream")}
        pg.screenshot(args.out, full_page=not args.viewport_only)
    print(json.dumps({"out": args.out, **state}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
