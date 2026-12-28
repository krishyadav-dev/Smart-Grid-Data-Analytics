"""Paper revision F5, AFTER RESULTS, DESCRIPTIVE: where the weather-year events fall.

Written after part1_counts.json showed that the pre-registered gate failed (pooled main-set 98 degC
test-origin event DT-days 16 < 20).  Nothing here is pre-registered and nothing here scores an alert.
It reads the first-crossing arrays the run saved (results/revision/f5/daycross_<year>.npz), the weather
years' ambient (data/era5_years, the frozen 2024 file for 2024) and the v2 metered load, and lists for
every main-set 98 degC event: date on the 2024 calendar, DT, first-crossing time, daily ambient maximum
and the DT's scaled daily K_p maximum.  It also writes the scored_once.json marker that locks the sealed
weather years against any later alert scoring (none was done: counts only, as pre-registered).

    python scripts/revision_f5_describe.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

OUT = ROOT / "results" / "revision" / "f5"
LABEL = "after results, descriptive (not pre-registered; written after the gate failed)"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    f5 = _load("f5_years_desc", ROOT / "scripts" / "revision_f5_thermal_years.py")
    e2 = f5.e2_module()
    m = f5.helpers(e2)
    inp = e2.load_inputs(m)
    f = f5.ALERT_SCALE_F
    names = list(inp["names"])
    days0 = pd.Timestamp("2024-01-01")
    kp_day = (inp["k"] * f).max(axis=2).reshape(-1, 96, len(names)).max(axis=1)     # [day, DT] scaled K_p max
    cnt = json.loads((OUT / "part1_counts.json").read_text(encoding="utf-8"))
    years = (f5.REPRO_YEAR,) + f5.WEATHER_YEARS
    out = {"label": LABEL, "alert_scale_f": f, "set": "main", "threshold_c": 98.0, "years": {}}
    cal_days = {}
    for y in years:
        z = np.load(OUT / f"daycross_{y}.npz")
        origins, a = z["origins"], z["ref_main_98"]
        ta = f5.year_ambient(y, inp["idx"]).reshape(-1, 96)
        rows = []
        for r, c in zip(*np.where(~np.isnan(a))):
            d = int(origins[r])
            date = (days0 + pd.Timedelta(days=d)).strftime("%m-%d")
            rows.append({"date_on_2024_calendar": date, "dt": names[c], "first_cross_h": round(float(a[r, c]) / 60, 3),
                         "carry_over_first_15min": bool(a[r, c] < f5.CARRYOVER_CUT_MIN),
                         "ambient_max_c": round(float(ta[d].max()), 2),
                         "scaled_kp_max_pu": round(float(kp_day[d, c]), 4)})
            if y != f5.REPRO_YEAR:
                cal_days.setdefault(date, []).append(y)
        out["years"][str(y)] = {"events": rows, "n": len(rows),
                                "check_equals_part1_counts": len(rows) == cnt["years"][str(y)]["main"]["98"]["test_origins"]}
    out["pooled_2015_2023_by_calendar_day"] = {d: {"years": ys, "n": len(ys)} for d, ys in sorted(cal_days.items())}
    out["distinct_calendar_days_2015_2023"] = len(cal_days)
    out["pooled_2015_2023_events"] = sum(len(v) for v in cal_days.values())
    # ambient maximum on E2's 2024 event days in every weather year (the 2024 heatwave days)
    hw = [f"06-{d}" for d in range(13, 19)] + ["08-16"]
    amb = {}
    for y in years:
        ta = f5.year_ambient(y, inp["idx"]).reshape(-1, 96)
        amb[str(y)] = {d: round(float(ta[(pd.Timestamp(f"2024-{d}") - days0).days].max()), 2) for d in hw}
    out["ambient_max_on_2024_event_days_c"] = amb
    out["scaled_kp_max_dt_634_1_on_2024_event_days_pu"] = {
        d: round(float(kp_day[(pd.Timestamp(f"2024-{d}") - days0).days, names.index("dt_634_1")]), 4) for d in hw}
    path = OUT / "descriptive_event_days.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8", newline="\n")
    # lock: the sealed weather years were opened once (labels_opened.json) and are not alert-scored
    scored = OUT / "scored_once.json"
    if not scored.exists():
        opened = json.loads((OUT / "labels_opened.json").read_text(encoding="utf-8"))
        scored.write_text(json.dumps({
            "written": time.strftime("%Y-%m-%d %H:%M:%S"),
            "preregistration_commit": opened["preregistration_commit"],
            "alert_scoring_done": False,
            "why": "pre-registered gate failed: pooled main-set 98 degC test-origin event DT-days "
                   f"{cnt['P1_S6']['pooled_main_98']} < {cnt['P1_S6']['gate']} (part1_counts.json P1_S6); counts only",
            "counts_file": "results/revision/f5/part1_counts.json", "counts_sha256": _sha(OUT / "part1_counts.json"),
            "sweep_file": "results/revision/f5/part1_f_sweep.json", "sweep_sha256": _sha(OUT / "part1_f_sweep.json"),
            "lock": "this file makes revision_f5_thermal_years.py run refuse to run again; the 2015-2023 weather "
                    "years must not be alert-scored later under this pre-registration"}, indent=2),
            encoding="utf-8", newline="\n")
    print(json.dumps({"pooled": out["pooled_2015_2023_events"], "distinct_days": out["distinct_calendar_days_2015_2023"],
                      "by_day": out["pooled_2015_2023_by_calendar_day"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
