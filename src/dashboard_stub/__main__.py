r"""``python -m src.dashboard_stub`` - run the stub with uvicorn.

PowerShell::

    venv\Scripts\python -m src.dashboard_stub --listener http://127.0.0.1:8000 --port 8080
"""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from .app import StubSettings, create_app


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.dashboard_stub")
    ap.add_argument("--listener", default="http://127.0.0.1:8000", help="the Layer 2 listener's base URL")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--feed-dir", default=None)
    ap.add_argument("--live-dir", default=None)
    args = ap.parse_args(argv)
    kw = {"listener_url": args.listener, "port": args.port}
    if args.feed_dir:
        kw["feed_dir"] = Path(args.feed_dir)
    if args.live_dir:
        kw["live_dir"] = Path(args.live_dir)
    uvicorn.run(create_app(StubSettings(**kw)), host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
