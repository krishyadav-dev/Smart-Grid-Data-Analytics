"""F7b post-scoring summariser: the pre-registered G11 breaking rule."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import revision_f7b_results as RS  # noqa: E402


def _row(f7, fz, p):
    return {"f7b": {"k": f7, "p_vs_baseline": p}, "frozen": {"k": fz}}


def test_breaks_on_p_and_on_frozen():
    assert RS.breaks(_row(98, 86, 0.0002)) == []
    assert len(RS.breaks(_row(89, 86, 0.125))) == 1          # p only
    assert len(RS.breaks(_row(85, 86, 0.01))) == 1           # below frozen only
    assert len(RS.breaks(_row(80, 86, 0.5))) == 2            # both
    assert RS.breaks(_row(86, 86, 0.0499)) == []             # equal to frozen and p just below alpha: holds


def test_first_break_order_and_monotone():
    items = [("0.9", _row(99, 86, 0.001)), ("0.5", _row(90, 86, 0.2)), ("0.25", _row(97, 86, 0.001))]
    out = RS.first_break(items)
    assert out["first_breaking"] == "0.5"
    assert out["breaks_at"] == ["0.5"] and out["holds_at"] == ["0.9", "0.25"]
    assert out["monotone"] is False
    assert RS.first_break([("1", _row(99, 86, 0.001))])["first_breaking"] is None
