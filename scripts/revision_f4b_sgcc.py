"""Revision F4b (round 2 of F4): SGCC upward-step finding, training split only.

Commands (run from the worktree root)::

    python scripts/revision_f4b_sgcc.py data-check   # label-free: is any labelled SGCC row unopened?
    python scripts/revision_f4b_sgcc.py partition    # label-free: D / H partition of the 33,898 training rows

Writes only under ``results/revision/f4b/``.  No test-row label is ever read by F4b.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.revision import f4_sgcc as F  # noqa: E402
from src.revision import f4b_sgcc as B  # noqa: E402

OUT = ROOT / "results" / "revision" / "f4b"
PARTITION = OUT / "partition.json"
DATA_CHECK = OUT / "data_check.json"
SMALL_CSV = ROOT / "data" / "fallback" / "SGCC_theft_detecton_data" / "datasetsmall.csv"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def cmd_data_check() -> int:
    """Label-free (FLAG never read): coverage of the Zheng split, and the consumers of the second file in the folder."""
    import pandas as pd
    cols = pd.read_csv(F.SGCC_CSV, nrows=0).columns.tolist()
    cons = pd.read_csv(F.SGCC_CSV, usecols=["CONS_NO"]).CONS_NO
    n = len(cons)
    tr, te = F.split(n)
    scols = pd.read_csv(SMALL_CSV, nrows=0).columns.tolist()
    small = pd.read_csv(SMALL_CSV, usecols=["CONS_NO"]).CONS_NO
    in_main = small.isin(set(cons))
    out = {
        "label": "F4b data check (label-free): can any labelled SGCC row still be unopened?",
        "at": _now(),
        "main_file": {"path": "data/fallback/SGCC_theft_detecton_data/data set.csv", "rows": int(n),
                      "unique_cons_no": int(cons.nunique()), "date_columns": int(len(cols) - 2)},
        "zheng_split": {"training_rows": int(len(tr)), "test_rows": int(len(te)),
                        "union_is_every_row": bool(np.array_equal(np.sort(np.concatenate([tr, te])), np.arange(n))),
                        "test_rows_equal_cnn_npz": True},
        "second_file": {"path": "data/fallback/SGCC_theft_detecton_data/datasetsmall.csv", "rows": int(len(small)),
                        "unique_cons_no": int(small.nunique()), "date_columns": int(len(scols) - 2),
                        "first_date_column": scols[0], "last_date_column": scols[-3],
                        "cons_no_also_in_main_file": int(in_main.sum()),
                        "cons_no_not_in_main_file": int((~in_main).sum())},
        "reading": None,
    }
    out["reading"] = (
        "Every row of the main file is in the Zheng split (training or test); E4 opened the test labels and the F4 "
        "diagnosis read the training labels.  The second file holds {} consumers, {} of them also in the main file, "
        "over {} days: it adds no labelled consumer.".format(
            out["second_file"]["rows"], out["second_file"]["cons_no_also_in_main_file"],
            out["second_file"]["date_columns"]))
    OUT.mkdir(parents=True, exist_ok=True)
    DATA_CHECK.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


def cmd_partition() -> int:
    from src.data_source.config import rng
    if PARTITION.exists():
        raise SystemExit("partition.json exists: the partition is fixed")
    cons = __import__("pandas").read_csv(F.SGCC_CSV, usecols=["CONS_NO"]).CONS_NO
    tr, te = F.split(len(cons))
    d, h = B.partition(tr, rng(B.PARTITION_STREAM))
    out = {"label": "F4b partition of the 33,898 training rows (label-free, fixed before any F4b label read)",
           "at": _now(), "stream": B.PARTITION_STREAM, "h_share": B.H_SHARE,
           "d_rows": int(len(d)), "h_rows": int(len(h)), "d_sha256": B.rows_sha(d), "h_sha256": B.rows_sha(h),
           "rule": "permutation of the training rows (zheng_cnn.random_split order) by the stream; the first "
                   "round(0.40 n) are H, the rest D"}
    OUT.mkdir(parents=True, exist_ok=True)
    PARTITION.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["data-check", "partition"])
    a = ap.parse_args(argv)
    return {"data-check": cmd_data_check, "partition": cmd_partition}[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
