"""F8 (desk search for public real event data): summarise results/revision/f8/candidates.json into results.json.

No data is downloaded and no engine is run. The counts in results.json are derived only from candidates.json so that
every number in results/revision/f8/report.md can be traced to a committed file.

    python scripts/revision_f8_summary.py
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "revision" / "f8"


def passes(value: str) -> bool:
    """A screening value passes if it starts with 'yes' or the criterion does not apply ('n/a', 'done')."""
    return value.startswith("yes") or value in ("n/a", "done")


def summarise(cands: dict) -> dict:
    items = cands["candidates"]
    criteria = list(cands["screening_criteria_our_choice"])
    engines = Counter()
    for c in items:
        for e in c["engine"]:
            engines[e.split(" (")[0]] += 1
    passes_all = [c["id"] for c in items if all(passes(c["screening"][k]) for k in criteria)]
    fails_only = {}
    for c in items:
        failed = [k for k in criteria if not passes(c["screening"][k])]
        fails_only[c["id"]] = failed
    return {
        "package": "F8",
        "access_date": cands["access_date"],
        "candidates_read": len(items),
        "searched_not_listed": len(cands["searched_not_listed"]),
        "candidates_passing_all_screening_criteria": passes_all,
        "usable_within_revision": cands["usable_within_revision"],
        "near_qualifier": cands["near_qualifier"],
        "near_qualifier_failed_criteria": fails_only[cands["near_qualifier"]],
        "failed_criteria_by_candidate": fails_only,
        "engine_mentions": dict(sorted(engines.items())),
        "indian_candidates": [c["id"] for c in items if "India" in c["region_voltage"] and "not stated" not in c["region_voltage"]],
        "registration_or_subscription_gated": [
            c["id"] for c in items
            if any(w in c["registration"].lower() for w in ("required", "account", "subscription", "request form"))
        ],
        "class_by_candidate": {c["id"]: c["class"] for c in items},
        "future_work_ranked": cands["future_work_ranked"],
    }


def main() -> None:
    cands = json.loads((OUT / "candidates.json").read_text(encoding="utf-8"))
    res = summarise(cands)
    (OUT / "results.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("candidates_read", "candidates_passing_all_screening_criteria",
                                          "usable_within_revision", "near_qualifier",
                                          "near_qualifier_failed_criteria")}, indent=1))


if __name__ == "__main__":
    main()
