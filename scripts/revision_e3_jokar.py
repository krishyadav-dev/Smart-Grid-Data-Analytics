"""Paper revision E3, step 3: the frozen Stage 5 Jokar detector trained on all six Jokar attacks (the
``circular`` fold), scored once on injection 4 (theft families N1-N4, none of which it was trained on).

Unchanged Stage 5 code path (:func:`ntl_detector.prepare`, :func:`ntl_detector.run_fold`, the
resumable chunk runner of ``run_layer3_ntl_inj2.py``), frozen C, gamma and q from
``config/layer3_ntl_params_v2.yaml`` (``folds.<variant>.circular``), test phase (models fitted on
January-June, July-December scored), 96 samples a day, consumer data from injection 4's head-end
archive.  Variants: ``update`` (primary, as Stage 5) and ``static`` (ablation).  Only the circular
fold is run (the leave-one-attack-out folds are not needed: every family is unseen by all of them).

Output ``results/layer3_v2/ntl_inj4/jokar_test_circular.npz`` (+ ``jokar_run.json``).  Run once.
Heavy: run through the revision queue::

    python scripts/revision_heavy.py --label e3-jokar -- python scripts/revision_e3_jokar.py
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from src.analytics import ntl_detector as D  # noqa: E402
from src.analytics import ntl_engine as N  # noqa: E402

PARAMS = ROOT / "config" / "layer3_ntl_params_v2.yaml"
INJ4 = ROOT / "results" / "layer3_v2" / "ntl_inj4"
AMI = INJ4 / "hes_archive" / "ami"
OUT = INJ4 / "jokar_test_circular.npz"
PARTS = INJ4 / "test_parts_96_circular"
RUN = INJ4 / "jokar_run.json"
FOLD = "circular"
VARIANTS = ("update", "static")
PARAMS_SHA256_STAGE5 = "78b1b7371d73185da16f98cb584d0dd885346104e33f66101a76c51e4be80d35"   # inj3 baseline_run.json


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def job(cid, rows, xs, days, params):
    from threadpoolctl import threadpool_limits
    out = []
    with threadpool_limits(1):
        for r, x in zip(rows, xs):
            p = D.prepare(x, days, r, "test")
            if p is None:
                out.append(None)
                continue
            res = {"k_star": p["base"]["cl"]["k_star"], "k_prime": p["base"]["cl"]["k_prime"],
                   "n_train_days": p["n_train_days"], "runs": {}}
            for v in VARIANTS:
                q = params[v][FOLD]
                res["runs"][v] = D.run_fold(p, D.FOLDS[FOLD], q["C"], q["gamma"], v)
            out.append(res)
    return cid, out


def main() -> int:
    import run_layer3_ntl_inj2 as R
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if OUT.exists():
        raise SystemExit(f"{OUT.name} exists (run once)")
    # the injection 3 baseline hashed a CRLF checkout of the same committed file; compare the content with either
    # line ending
    lf = PARAMS.read_bytes().replace(b"\r\n", b"\n")
    if PARAMS_SHA256_STAGE5 not in {hashlib.sha256(lf).hexdigest(), hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest()}:
        raise SystemExit("STOP: config/layer3_ntl_params_v2.yaml is not the frozen Stage 5 file")
    assert "_v2" in str(AMI)                                                     # guardrail G1
    t0 = time.perf_counter()
    p = yaml.safe_load(PARAMS.read_text(encoding="utf-8"))
    params, samples = p["folds"], p["samples_per_day"]
    ids, days, X = D.ami_vectors(AMI, samples)
    scored = R._run_chunks(job, list(range(len(ids))), X, days, PARTS, params, chunk=20)
    out_days = days[N.window_mask(days, D.PHASES["test"][2])]
    arrays = {}
    for v in VARIANTS:
        fl = np.full((len(scored), len(out_days)), -2, np.int8)
        sc = np.full((len(scored), len(out_days)), np.nan, np.float32)
        ad = np.zeros((len(scored), len(out_days)), bool)
        for i, s in enumerate(scored):
            if s is not None:
                r = s["runs"][v]
                fl[i], sc[i], ad[i] = r["flag"], r["score"], r["added"]
        arrays.update({f"flag__{v}__{FOLD}": fl, f"score__{v}__{FOLD}": sc, f"added__{v}__{FOLD}": ad})
    np.savez_compressed(OUT, ids=np.array(ids), days=np.asarray(out_days.strftime("%Y-%m-%d"), dtype="U10"),
                        **arrays)
    rec = {"file": OUT.relative_to(ROOT).as_posix(), "sha256": sha256(OUT),
           "params_file": PARAMS.relative_to(ROOT).as_posix(),
           "params": {v: params[v][FOLD] for v in VARIANTS}, "fold": FOLD, "fold_attacks": list(D.FOLDS[FOLD]),
           "variants": list(VARIANTS), "samples_per_day": samples, "households": len(ids),
           "skipped_fewer_than_min_train_days": int(sum(s is None for s in scored)),
           "ami": AMI.relative_to(ROOT).as_posix(), "elapsed_s": round(time.perf_counter() - t0, 1)}
    RUN.write_text(json.dumps(rec, indent=2, default=float), encoding="utf-8")
    print(json.dumps(rec, indent=2, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
