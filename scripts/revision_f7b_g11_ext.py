"""F7b G11 extension (written after the sealed scoring, NOT pre-registered): where does the F7b zone rule break
under network-MODEL error beyond the pre-registered grid?

The pre-registered G11 grid on the sealed 123-node draw (``g11.json``) did not reach a breaking point for the
uniform model line-length factor (0.25 - 4) and broke only for one seed at per-line sigma 0.5.  This extension
pushes both axes further on the 123-node DEVELOPMENT draw (``revision.f7b.dev``, 300 faults; stored per-fault dip
table ``dev/n123/faults.parquet``), so the opened sealed draw is not re-scored.  Only the rule's network model is
perturbed (data unchanged), exactly as ``revision_f7b.models_123`` does for the pre-registered sweep; the zone
answers are re-computed with the unchanged ``revision_f7b.zone_compare``.

Breaking rule: the pre-registered one (F7b no longer beats the baseline at one-sided p < 0.05, or F7b zone
correct < frozen engine zone correct).  Because n = 300 here gives more power than the sealed n = 100, the
effect sizes (F7b - baseline, F7b - frozen, as proportions) are reported next to it, and a second, power-free
reading "F7b correct <= baseline correct" is listed.

    python scripts/revision_f7b_g11_ext.py      # heavy queue; writes results/revision/f7b/g11_ext_dev.json
Streams: bootstrap revision.f7b.g11ext.dev.bootstrap; per-line errors revision.f7b.g11ext.lines.<sigma>.<seed>.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd
from pandapower.auxiliary import LoadflowNotConverged

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import revision_f7b as S  # noqa: E402
from src.data_source import config  # noqa: E402

FACTORS = (0.05, 0.1, 0.15, 0.2, 0.25, 0.33, 0.5, 0.67, 0.8, 0.9, 1.1, 1.25, 1.5, 2.0, 4.0, 6.0, 8.0, 12.0, 16.0)
SIGMAS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.75, 1.0)
SEEDS = tuple(range(10))
BOOT = "revision.f7b.g11ext.dev.bootstrap"
ALPHA = 0.05


def row(zc: dict, s_star: float) -> dict:
    n = zc["n"]
    out = {"n": n, "baseline": zc["baseline"]["k"], "s_star": s_star}
    for r, v in zc["rules"].items():
        out[r] = {"k": v["accuracy"]["k"], "b": v["vs_baseline"]["mcnemar"]["b"], "c": v["vs_baseline"]["mcnemar"]["c"],
                  "p_vs_baseline": v["vs_baseline"]["mcnemar_one_sided_p_engine_better"]}
    f7, fz, bl = out["f7b"]["k"], out["frozen"]["k"], out["baseline"]
    out["f7b_minus_baseline"] = (f7 - bl) / n
    out["f7b_minus_frozen"] = (f7 - fz) / n
    why = []
    if out["f7b"]["p_vs_baseline"] >= ALPHA:
        why.append("p_vs_baseline>=0.05")
    if f7 < fz:
        why.append("f7b<frozen")
    out["breaks_prereg_rule"] = why
    out["f7b_le_baseline"] = bool(f7 <= bl)
    return out


def main() -> int:
    t0 = time.time()
    tab = pd.read_parquet(S.DEV / "n123" / "faults.parquet")
    net, topo, _ = S.ctx_123()
    res = {"what": __doc__.split("\n\n")[0], "data": "results/revision/f7b/dev/n123/faults.parquet (revision.f7b.dev, "
           "300 faults; development)", "not_preregistered": True, "rule": __doc__.split("\n\n")[2].replace("\n", " "),
           "nominal": None, "line_factor": {}, "line_sigma": {}}
    g, m, f6 = S.models_123(net, topo)
    eps_f6 = S.F6_KAPPA * min(f6.values())
    res["nominal"] = row(S.zone_compare(tab, g, m, eps_f6, BOOT), m.detail["hi_min"])
    print("nominal", res["nominal"]["f7b"], flush=True)
    for f in FACTORS:
        try:
            g, m, _ = S.models_123(net, topo, line_factor=f)
        except LoadflowNotConverged as e:          # the perturbed MODEL network has no load-flow solution
            res["line_factor"][f"{f:g}"] = {"not_solved": f"{type(e).__name__}: {e}"}
            print("factor", f, "model load flow not converged", flush=True)
            continue
        res["line_factor"][f"{f:g}"] = row(S.zone_compare(tab, g, m, eps_f6, BOOT), m.detail["hi_min"])
        print("factor", f, res["line_factor"][f"{f:g}"]["f7b"], res["line_factor"][f"{f:g}"]["breaks_prereg_rule"],
              flush=True)
    for sg in SIGMAS:
        for sd in SEEDS:
            try:
                g, m, _ = S.models_123(net, topo, line_sigma=sg,
                                       rng=config.rng(f"revision.f7b.g11ext.lines.{sg:g}.{sd}"))
            except LoadflowNotConverged as e:
                res["line_sigma"][f"{sg:g}_s{sd}"] = {"not_solved": f"{type(e).__name__}: {e}"}
                continue
            res["line_sigma"][f"{sg:g}_s{sd}"] = row(S.zone_compare(tab, g, m, eps_f6, BOOT), m.detail["hi_min"])
        ks = [res["line_sigma"][f"{sg:g}_s{sd}"].get("f7b", {}).get("k") for sd in SEEDS]
        print("sigma", sg, ks, flush=True)
    # summaries
    solved = [k for k, v in res["line_factor"].items() if "not_solved" not in v]
    down = [k for k in sorted(solved, key=lambda k: -float(k)) if float(k) < 1]
    up = [k for k in sorted(solved, key=float) if float(k) > 1]

    def first(keys):
        b = [k for k in keys if res["line_factor"][k]["breaks_prereg_rule"]]
        le = [k for k in keys if res["line_factor"][k]["f7b_le_baseline"]]
        return {"order": keys, "first_breaking_prereg_rule": b[0] if b else None, "breaking": b,
                "first_f7b_le_baseline": le[0] if le else None}

    sig = {}
    for sg in SIGMAS:
        rows = [res["line_sigma"][f"{sg:g}_s{sd}"] for sd in SEEDS]
        unsolved = sum("not_solved" in r for r in rows)
        rows = [r for r in rows if "not_solved" not in r]
        if not rows:
            sig[f"{sg:g}"] = {"n_seeds": 0, "model_not_solved": unsolved, "seeds_breaking_prereg_rule": 0}
            continue
        sig[f"{sg:g}"] = {"model_not_solved": unsolved, "seeds_breaking_prereg_rule": sum(bool(r["breaks_prereg_rule"]) for r in rows),
                          "seeds_f7b_lt_frozen": sum(r["f7b"]["k"] < r["frozen"]["k"] for r in rows),
                          "seeds_f7b_le_baseline": sum(r["f7b_le_baseline"] for r in rows),
                          "f7b_k_min": min(r["f7b"]["k"] for r in rows), "f7b_k_median":
                          float(pd.Series([r["f7b"]["k"] for r in rows]).median()),
                          "f7b_k_max": max(r["f7b"]["k"] for r in rows), "n_seeds": len(rows)}
    res["summary"] = {"line_factor_down": first(down), "line_factor_up": first(up), "line_sigma": sig,
                      "line_factor_model_not_solved": [k for k, v in res["line_factor"].items() if "not_solved" in v],
                      "line_sigma_first_any_seed_breaking": next((s for s in sig if sig[s]["seeds_breaking_prereg_rule"]),
                                                                 None),
                      "line_sigma_first_half_seeds_breaking": next(
                          (s for s in sig if sig[s]["n_seeds"] and 2 * sig[s]["seeds_breaking_prereg_rule"] >= sig[s]["n_seeds"]), None)}
    res["run_s"] = time.time() - t0
    S.dump(S.OUT / "g11_ext_dev.json", res)
    print(json.dumps(res["summary"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
