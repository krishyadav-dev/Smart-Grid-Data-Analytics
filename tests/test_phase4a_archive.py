"""Phase 4a: the theft engine's consumer data taken from the Phase 2 head-end path (``offline_pipeline.AmiArchive``).

The archive must hold exactly what the meters reported (integer Wh blocks, float32 daily kWh, offline = no data),
in the AMI export's layout, so the unchanged theft-engine readers return the same arrays as from the export."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.analytics import ntl_detector as D
from src.analytics import ntl_engine as N
from src.data_source import consumer_meters as C
from src.ingestion.ami_map import AmiRoster
from src.offline_pipeline import AmiArchive, OfflineAmi
from tests.ami_helpers import make_fleet, write_roster


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    f = make_fleet(n=12, n_days=2, offline=[(5, 0), (7, 1)])
    roster = write_roster(tmp_path_factory.mktemp("roster") / "roster.csv", f)
    arch = AmiArchive(AmiRoster.load(roster), f.t0, f.n_days)
    OfflineAmi(f, C.EventSet(log={}, pushes=[]), run_name="t", roster_path=roster, log_reads=False).run(arch)
    return f, arch, roster


def test_archive_is_complete_and_equals_the_source(run):
    f, arch, _ = run
    chk = arch.check_complete()
    assert chk["complete"] and chk["documents"]["profile"] > 0 and chk["documents"]["daily"] == 3 * f.n_days
    assert np.array_equal(arch.wh, f.wh)                       # 0xFFFF = offline in both
    assert arch.daily.dtype == np.float32
    assert np.array_equal(np.nan_to_num(arch.daily, nan=-1), np.nan_to_num(f.daily, nan=-1))
    assert arch.households == f.household


def test_archive_refuses_nothing_silently(run):
    f, _, roster = run
    arch = AmiArchive(AmiRoster.load(roster), f.t0, f.n_days)
    docs = OfflineAmi(f, C.EventSet(log={}, pushes=[]), run_name="t", roster_path=roster, log_reads=False).run()
    prof = [d for d in docs if "t_first_end" in d]
    for d in docs[:-1]:
        arch(d)
    assert not arch.check_complete()["complete"]               # the last document never arrived
    arch(docs[-1])
    arch(prof[0])                                              # one profile document twice
    chk = arch.check_complete()
    assert not chk["complete"] and chk["blocks_duplicated"] > 0


def test_archive_files_give_the_engine_the_same_arrays(run, tmp_path):
    """Writing the archive and the source in the export layout, the theft engine's readers return equal arrays."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    f, arch, _ = run
    (tmp_path / "hes").mkdir()
    (tmp_path / "src").mkdir()
    arch.write_profile_month(tmp_path / "hes" / "ami_2024-03.parquet")
    ts = pd.date_range(f.t0, periods=f.n_blocks, freq="15min")
    miss = f.wh == C.U16_MISSING
    arrays = [pa.array(ts.values)] + [pa.array(np.where(miss[i], 0, f.wh[i]).astype(np.uint16), mask=miss[i])
                                      for i in range(f.n_meters)]
    pq.write_table(pa.Table.from_arrays(arrays, names=["timestamp"] + f.household), tmp_path / "src" / "ami_2024-03.parquet",
                   compression="zstd")
    for samples in (24, 96):
        a = D.ami_vectors(tmp_path / "hes", samples)
        b = D.ami_vectors(tmp_path / "src", samples)
        assert a[0] == b[0] and a[1].equals(b[1])
        assert np.array_equal(a[2], b[2], equal_nan=True) and a[2].dtype == b[2].dtype
    arch.daily_long().to_parquet(tmp_path / "hd.parquet", index=False)
    m = N.read_household_daily(tmp_path / "hd.parquet")
    assert list(m.index) == f.household
    assert np.array_equal(m.to_numpy(), f.daily.astype(float), equal_nan=True)


def test_archive_rejects_a_block_outside_its_window(run):
    f, _, roster = run
    arch = AmiArchive(AmiRoster.load(roster), f.t0 + pd.Timedelta(days=1), 1)
    docs = OfflineAmi(f, C.EventSet(log={}, pushes=[]), run_name="t", roster_path=roster, log_reads=False).run()
    with pytest.raises(ValueError, match="outside"):
        for d in docs:
            arch(d)
