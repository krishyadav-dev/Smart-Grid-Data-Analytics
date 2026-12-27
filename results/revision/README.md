# Paper revision outputs (iCONECCT-2027, paper 1010)

Plan: `results/final/revision/paper_revision_plan.md` (HTML view next to it).
One folder per experiment (`e0` ... `e6`), written only by that experiment's scripts on its branch
`revision/<exp>`; regenerable data (parquet, npz, pt, pkl, jsonl.gz, parts) are git-ignored, JSON and
Markdown records are versioned.

- `guard/frozen_manifest.json`: SHA-256 of every frozen dataset-v2 input and output, taken on
  `revision/integration` before any experiment (`scripts/revision_guard.py`).
- Heavy CPU/GPU jobs run one at a time through `scripts/revision_heavy.py` (lock in the git common dir).
- Every result here is "after review": decided or computed after the reviewers' comments of 23 Dec 2026.
