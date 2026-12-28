"""Paper revision E3, after results, descriptive: bootstrap intervals for the Jokar static ablation.

The committed scoring code (``scripts/revision_e3_score.py open``) computed no intervals for Jokar static
(it passed ``counts=None``), so the pre-registered above-chance rule could not be applied to the ablation.
This script adds them AFTER the result of record was written, so everything it writes is labelled
"after results, descriptive"; ``test_results.json`` is not touched and stays the result of record.

It reuses the committed scoring functions unchanged and the same cluster-bootstrap draw (56 source groups,
2,000 resamples, stream ``revision.e3.inj4.boot``), so the intervals are paired with those of Jokar update
and C1 in ``test_results.json``.  It also checks that the point values it recomputes equal those already
recorded in ``test_results.json`` (and stops if they do not).

    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_e3_static_ci.py
    -> results/revision/e3/static_ci_descriptive.json
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402

import revision_e3_score as S  # noqa: E402
from src.analytics import evaluate as V  # noqa: E402
from src.analytics import leakage as L  # noqa: E402

OUT = S.E3 / "static_ci_descriptive.json"


def main() -> int:
    if not S.OPENED.exists() or not S.TEST_RESULTS.exists():
        raise SystemExit("STOP: the result of record does not exist yet; this is an after-results addition")
    t0 = time.perf_counter()
    rec = json.loads(S.TEST_RESULTS.read_text(encoding="utf-8"))
    opened = json.loads(S.OPENED.read_text(encoding="utf-8"))
    rel = S.INJ4_JOKAR.relative_to(ROOT).as_posix()
    if S.sha256(S.INJ4_JOKAR) != opened["inputs_sha256"][rel]:
        raise SystemExit(f"STOP: {rel} differs from the file scored at the opening")
    labels = V.load_household_labels(ROOT / L.INJ4_SEALED_DIR)
    dets = {"jokar_update": S.Jokar(S.INJ4_JOKAR, "update"), "jokar_static": S.Jokar(S.INJ4_JOKAR, "static")}
    ids = dets["jokar_update"].ids
    counts = S.cluster_counts(ids, S.STREAMS["open"])
    res = {name: S.detector_metrics(det, labels, S.FAMILIES, counts) for name, det in dets.items()}

    # the recomputed point values must equal the result of record
    for name in dets:
        old = rec["detectors"][name]
        new = res[name]
        pairs = [(old["macro"]["average_precision"], new["macro"]["average_precision"]),
                 (old["macro"]["precision_at_1pct"], new["macro"]["precision_at_1pct"])]
        pairs += [(old["per_family"][k]["average_precision"], new["per_family"][k]["average_precision"])
                  for k in S.FAMILIES]
        if not all(np.isclose(a, b, rtol=0, atol=1e-12) for a, b in pairs):
            raise SystemExit(f"STOP: {name} point values differ from test_results.json")
    # the update intervals must equal the recorded ones (same draw, same code)
    if not np.allclose(res["jokar_update"]["ci95"]["macro_average_precision"],
                       rec["detectors"]["jokar_update"]["ci95"]["macro_average_precision"], rtol=0, atol=1e-12):
        raise SystemExit("STOP: the bootstrap draw does not reproduce the recorded Jokar update interval")

    st = res["jokar_static"]
    per = st["per_family"]
    ci_fam = st["ci95"]["per_family_average_precision"]
    rule = {k: {"ci95_low": ci_fam[k][0], "prevalence": per[k]["prevalence"],
                "above_chance": bool(ci_fam[k][0] > per[k]["prevalence"])} for k in S.FAMILIES}
    out = {"label": "after results, descriptive: Jokar static (ablation) bootstrap intervals, added after "
                    "test_results.json was written; the committed scoring code computed none for static",
           "result_of_record": S.TEST_RESULTS.relative_to(ROOT).as_posix(),
           "interval": rec["interval"],
           "check": "point values of jokar_update and jokar_static equal test_results.json; the Jokar update "
                    "macro AP interval equals the recorded one (same draw)",
           "jokar_static": {"macro": st["macro"],
                            "ci95": st["ci95"],
                            "per_family_average_precision": {k: per[k]["average_precision"] for k in S.FAMILIES},
                            "above_chance_rule": rule},
           "static_minus_update_macro_ap": {
               "point": st["macro"]["average_precision"] - res["jokar_update"]["macro"]["average_precision"],
               "ci95": V.percentile_ci(st["_boot_macro_ap"] - res["jokar_update"]["_boot_macro_ap"])},
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    OUT.write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "label"}, indent=2, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
