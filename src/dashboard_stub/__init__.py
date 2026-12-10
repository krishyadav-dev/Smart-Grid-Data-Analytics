"""Layer 4 stub (Phase 5): a read-only demonstration dashboard, replaceable by the real Layer 4.

FastAPI serving one static page (plain JavaScript, no build step, no database).  It reads the listener's REST API and
SSE stream, the alert JSONL and the live-state file written by the Layer 3 live runner, the feed files written by
``scripts/build_stub_feed.py`` and two configuration files.  It never reads a label, a truth file or the blind-test
draw (injection 3) (``tests/dashboard_stub/test_guard.py``).  The contract for the real Layer 4 is ``INTERFACE.md``.
"""
