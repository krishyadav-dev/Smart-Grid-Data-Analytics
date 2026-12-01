"""Phase 4b consumer theft detector candidates (design ``results/final/phase4/phase4b_design.md``, approved by the
owner 2026-12-02 with changes).

Engine inputs only: the consumer meters' daily energy from the Phase 2 head-end path, the DT meters' energy, the
head-end roster (household -> DT) and, for the twin rule only, the source-group exclusion mask
(:func:`same_source_mask`, owner decision D3).  No voltage, no labels, no LV-overlay file, no GIS.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data_source.config import PROJECT_ROOT


# --------------------------------------------------------------------------
# Twin rule (owner decision D3): the only reader of the source-group file
# --------------------------------------------------------------------------

def same_source_mask(households, path: str | Path | None = None) -> np.ndarray:
    """(n, n) boolean mask over ``households``: True where two households share an eMARC source (the diagonal
    included), i.e. the pairs a peer comparison must exclude.  Only a mask leaves this function (decision D3)."""
    p = Path(path) if path is not None else PROJECT_ROOT / "results" / "layer3_v2" / "ntl" / "source_groups_v2.parquet"
    g = pd.read_parquet(p, columns=["household", "source_group"]).set_index("household").source_group
    code = g.reindex(list(households))
    if code.isna().any():
        raise ValueError(f"{int(code.isna().sum())} households have no source group")
    c = code.to_numpy()
    return c[:, None] == c[None, :]
