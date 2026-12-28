"""F2 headline numbers and report tables from the scored summary (after the sealed scoring; no new scoring).

    python scripts/revision_f2_results.py

Reads ``results/revision/f2/summary.json`` (written once by ``revision_f2_score.py run``), the marker
``scored_once.json`` and the pre-registration; writes ``results/revision/f2/results.json`` (headline numbers,
each with its source key in ``summary.json``) and ``results/revision/f2/tables.md`` (``revision_f2_tables.py``),
and inserts the tables into ``report.md`` between the ``<!-- tables:begin -->`` / ``<!-- tables:end -->``
markers.  Nothing here changes a pass/fail: verdicts are copied from ``summary.json``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "revision" / "f2"
SUMMARY = OUT / "summary.json"
VARS = ("frozen", "sas", "lf", "gaps", "f2", "f2_sas")


def _core_range(levels: list[dict], v: str, key: str) -> list[float] | None:
    xs = [x for lv in levels if lv["core"] for x in lv["variants"][v][key]]
    return [min(xs), max(xs)] if xs else None


def headline(s: dict, prereg: dict, marker: dict) -> dict:
    sc_out = {}
    for sc, d in s["scenarios"].items():
        sc_out[sc] = {
            "group": d["group"][0],
            "core_levels": d["verdict"]["f2"]["core_levels"],
            "core_error_pct_range": {v: _core_range(d["levels"], v, "error_pct_per_seed") for v in VARS},
            "core_mae_kwh_range": {v: _core_range(d["levels"], v, "mae_kwh_per_seed") for v in VARS},
            "verdict": {v: {k: d["verdict"][v][k] for k in ("scenario_pass", "scenario_pass_annual",
                                                            "scenario_pass_mae", "core_levels_pass",
                                                            "first_failing_level", "first_failing_level_annual")}
                        for v in VARS},
            "source": f"results/revision/f2/summary.json scenarios.{sc}",
        }
    g11 = {sw: {"breaking": d["breaking"], "source": f"results/revision/f2/summary.json g11.{sw}.breaking"}
           for sw, d in s["g11"].items()}
    return {
        "label": "F2 headline (sealed streams revision.f2.sealed/*, scored once); extension designed after the E5 "
                 "results were seen, tested on fresh sealed draws (D7). Every value is copied from "
                 "results/revision/f2/summary.json at the key named in 'source'",
        "preregistration_commit": marker["preregistration_commit"],
        "scored_once_opened_at": marker["opened_at"],
        "annual_error_band_pct": s["band_pct"], "dt_day_mae_max_kwh": s["mae_max_kwh"],
        "band_source": "results/revision/f2/preregistration.json criteria",
        "fix_verdict": s["fix_verdict"], "fix_verdict_source": "results/revision/f2/summary.json fix_verdict",
        "group_pass": s["group_pass"], "group_pass_source": "results/revision/f2/summary.json group_pass",
        "drift_flag": s["drift_flag"], "drift_flag_source": "results/revision/f2/summary.json drift_flag",
        "scenarios": sc_out, "g11": g11,
        "recommended": prereg["recommended"], "primary_gap_rule": prereg["primary_gap_rule"],
    }


def main() -> int:
    s = json.loads(SUMMARY.read_text(encoding="utf-8"))
    prereg = json.loads((OUT / "preregistration.json").read_text(encoding="utf-8"))
    marker = json.loads((OUT / "scored_once.json").read_text(encoding="utf-8"))
    (OUT / "results.json").write_text(json.dumps(headline(s, prereg, marker), indent=2), encoding="utf-8")
    tables = subprocess.run([sys.executable, str(ROOT / "scripts" / "revision_f2_tables.py"), str(SUMMARY)],
                            capture_output=True, check=True, encoding="utf-8").stdout
    (OUT / "tables.md").write_text(tables, encoding="utf-8")
    rep = OUT / "report.md"
    r = rep.read_text(encoding="utf-8")
    a, b = "<!-- tables:begin -->", "<!-- tables:end -->"
    if a in r and b in r:
        r = r[:r.index(a) + len(a)] + "\n" + tables + "\n" + r[r.index(b):]
        rep.write_text(r, encoding="utf-8")
    print(json.dumps({"fix_verdict": s["fix_verdict"], "drift_flag": s["drift_flag"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
