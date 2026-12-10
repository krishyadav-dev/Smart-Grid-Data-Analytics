"""Network conditions for the operations map: transformer health, theft suspects, meter status.

One call (``GET /api/ops/conditions?date=&time=``) answers "what does the network look like at this moment":

- **Health** per DT: hot-spot temperature (dataset v2 thermal feed, 15-min, for the days it covers - the replay
  day - with the LSTM forecast for the next four hours; otherwise the daily maximum of the simulated year),
  peak loading and voltage unbalance (simulated year, daily maxima), and the share of consumer meters reporting.
  A DT is ``alarm``/``watch``/``ok`` on the worst of these against the limits in ``LIMITS``.
- **Theft** for the month of the date (dataset v2 feed, July-December 2024): the 1 % inspection lists of method
  C1 (energy-reducing attacks) and the Stage 5 detector (tariff-shift attacks), and the DT energy balance.
- **Meters**: per DT, consumer meters known, reporting and unreachable (the live run's last bulk read).

Every input is an engine output or a measured quantity; no label or truth file is read.
"""

from __future__ import annotations

import json
from datetime import date as Date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import detail, geo

# [our choice] watch / alarm thresholds; the hot-spot alarm is the IS 1180 / IS 2026-7 normal-cycle limit (98 degC)
LIMITS = {
    "hotspot_c": {"watch": 85.0, "alarm": 98.0, "label": "Hot-spot temperature", "unit": "°C"},
    "loading_pct": {"watch": 80.0, "alarm": 100.0, "label": "Peak loading", "unit": "% of rating"},
    "vu_pct": {"watch": 1.5, "alarm": 2.0, "label": "Voltage unbalance", "unit": "%"},
    "unreachable_pct": {"watch": 1.0, "alarm": 5.0, "label": "Meters not reporting", "unit": "%"},
}
FEED = ("final", "phase5", "feed")
LIVE = ("final", "phase5", "live")


def _read(p: Path) -> Optional[dict]:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


@lru_cache(maxsize=2)
def _feed(results_dir: Path) -> dict:
    f, lv = results_dir.joinpath(*FEED), results_dir.joinpath(*LIVE)
    return {"thermal": _read(f / "thermal_days.json"), "c1": _read(f / "theft_c1.json"),
            "s5": _read(f / "theft_stage5.json"), "balance": _read(f / "theft_balance.json"),
            "meta": _read(f / "meta.json"), "live": _read(lv / "live_state.json")}


def _by_dt(series: dict, idx: int, meter_to_dt: dict) -> dict:
    out = {}
    for k, v in (series or {}).items():
        dt = meter_to_dt.get(k, k)
        x = v[idx] if idx is not None and idx < len(v) else None
        out[dt] = None if x is None else float(x)
    return out


def _status(v: Optional[float], key: str) -> str:
    if v is None:
        return "unknown"
    lim = LIMITS[key]
    return "alarm" if v >= lim["alarm"] else "watch" if v >= lim["watch"] else "ok"


def conditions(results_dir: Path, config_dir: Path, data_dir: Path, day: Optional[str], hhmm: Optional[str]) -> dict:
    feed = _feed(results_dir)
    meta = geo.meta(config_dir)
    meter_to_dt = {m["meter_id"]: m["load_id"] for m in meta["meters"] if m["role"] == "dt"}
    dts = [m["load_id"] for m in meta["meters"] if m["role"] == "dt"]

    # the moment: a 2024 date and a time of day (default: today's calendar day and time, in 2024)
    now = datetime.now()
    try:
        d = Date.fromisoformat(day) if day else Date(2024, now.month, min(now.day, 28) if now.month == 2 else now.day)
    except ValueError:
        d = Date(2024, 10, 25)
    if d.year != 2024:
        d = d.replace(year=2024)
    try:
        hh, mm = (int(x) for x in (hhmm or f"{now.hour:02d}:{now.minute:02d}").split(":")[:2])
    except ValueError:
        hh, mm = 12, 0
    key = d.isoformat()
    step = min(95, (hh * 60 + mm) // 15)

    # ---- simulated year (daily maxima)
    grid = detail.grid_daily(results_dir, config_dir, data_dir)
    therm = detail.thermal_daily(results_dir, config_dir, data_dir)
    vu = detail.vuf_daily(results_dir, config_dir)
    gi = grid["days"].index(key) if grid.get("available") and key in grid["days"] else None
    ti = therm["days"].index(key) if therm.get("available") and key in therm["days"] else None
    vi = vu["days"].index(key) if vu.get("available") and key in vu["days"] else None
    loading = _by_dt(grid.get("dt_load_pct_max"), gi, meter_to_dt) if gi is not None else {}
    hs_day = _by_dt(therm.get("theta_h_max_c"), ti, meter_to_dt) if ti is not None else {}
    vu_day = _by_dt(vu.get("max_pct"), vi, meter_to_dt) if vi is not None else {}

    # ---- dataset v2 thermal feed (15-min) when it covers the day
    th = (feed["thermal"] or {}).get("days", {}).get(key)
    th_dts = (feed["thermal"] or {}).get("dts", [])
    hs_now, hs_fc, hs_src = {}, {}, "daily maximum, simulated year"
    if th:
        ref, fc = th["reference_theta_h"], th.get("forecast_lstm_theta_h")
        for j, dt in enumerate(th_dts):
            hs_now[dt] = round(ref[step][j], 1)
            if fc:
                hs_fc[dt] = round(max(row[j] for row in fc[step:min(96, step + 16)]), 1)
        hs_src = "dataset v2 thermal engine, 15-min (LSTM forecast for the next 4 h)"

    # ---- meters (live run, last bulk read)
    live = {c["dt"]: c for c in ((feed["live"] or {}).get("consumers") or [])}

    # ---- theft (month of the date, July-December)
    month = key[:7]
    months = [m["month"] for m in ((feed["c1"] or {}).get("months") or [])]
    m_used = month if month in months else (months[-1] if months and month > months[-1] else (months[0] if months else None))

    def month_list(doc, m):
        for x in (doc or {}).get("months", []):
            if x["month"] == m:
                return x
        return None
    c1, s5 = month_list(feed["c1"], m_used), month_list(feed["s5"], m_used)
    suspects: dict[str, dict] = {}
    for src, doc in (("c1", c1), ("stage5", s5)):
        for r in (doc or {}).get("list_1pct", []):
            s = suspects.setdefault(r["meter_id"], {"meter_id": r["meter_id"], "household": r["household"],
                                                    "dt": r["dt"], "methods": []})
            s["methods"].append(src)
            if src == "c1":
                s.update({"rank_c1": r["rank"], "score_t": r.get("score_t"), "step_day": r.get("step_day"),
                          "drop_kwh_per_day": r.get("drop_kwh_per_day")})
            else:
                s.update({"rank_stage5": r["rank"], "flag_share": r.get("flag_share")})
    bal = feed["balance"] or {}
    bi = bal.get("months", []).index(m_used) if m_used in bal.get("months", []) else None

    out_dts = {}
    counts = {"ok": 0, "watch": 0, "alarm": 0, "unknown": 0}
    for dt in dts:
        c = live.get(dt, {})
        n, unr = c.get("meters"), c.get("unreachable")
        unr_pct = round(100.0 * unr / n, 2) if n else None
        hs = hs_now.get(dt, hs_day.get(dt))
        vals = {"hotspot_c": hs, "loading_pct": loading.get(dt), "vu_pct": vu_day.get(dt), "unreachable_pct": unr_pct}
        st = {k: _status(v, k) for k, v in vals.items()}
        worst = "alarm" if "alarm" in st.values() else "watch" if "watch" in st.values() else \
            "ok" if "ok" in st.values() else "unknown"
        counts[worst] += 1
        out_dts[dt] = {
            "status": worst, "checks": st,
            "hotspot_c": None if hs is None else round(hs, 1), "hotspot_forecast_c": hs_fc.get(dt),
            "hotspot_day_max_c": hs_day.get(dt), "loading_pct": None if loading.get(dt) is None else round(loading[dt], 1),
            "vu_pct": None if vu_day.get(dt) is None else round(vu_day[dt], 2),
            "meters": n, "reporting": c.get("reporting"), "unreachable": unr, "unreachable_pct": unr_pct,
            "theft_balance_kwh": (bal.get("per_dt", {}).get(dt) or [None] * 12)[bi] if bi is not None else None,
            "suspects": sum(1 for s in suspects.values() if s["dt"] == dt),
        }
    return {
        "date": key, "time": f"{hh:02d}:{mm:02d}", "month": m_used, "month_requested": month,
        "dts": out_dts, "health_counts": counts,
        "suspects": sorted(suspects.values(), key=lambda s: (s.get("rank_c1") or 999, s.get("rank_stage5") or 999)),
        "theft": {"months": months, "list_size_c1": (c1 or {}).get("list_size"), "list_size_stage5": (s5 or {}).get("list_size"),
                  "eligible": (c1 or {}).get("n_eligible"), "method_c1": (feed["c1"] or {}).get("method"),
                  "method_stage5": (feed["s5"] or {}).get("method"), "balance_method": bal.get("method"),
                  "balance_unit": bal.get("unit", "kWh")},
        "meters": {"consumers": sum(c.get("meters", 0) for c in live.values()) or None,
                   "reporting": sum(c.get("reporting", 0) for c in live.values()) or None,
                   "unreachable": sum(c.get("unreachable", 0) for c in live.values()),
                   "read": "last bulk read of the recorded live day (dataset v2)",
                   "dt_meters": [{"meter_id": m["meter_id"], "load_id": m["load_id"], "role": m["role"]}
                                 for m in meta["meters"] if m["physical"]]},
        "limits": LIMITS,
        "sources": {"hotspot": hs_src, "loading": "simulated year 2024, daily maximum of the worst phase",
                    "vu": "simulated year 2024, daily maximum", "theft": "dataset v2 feed (development draw), "
                    "demonstration data", "meters": "dataset v2 live run, last bulk read",
                    "data": (feed["meta"] or {}).get("data")},
    }
