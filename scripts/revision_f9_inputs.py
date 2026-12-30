"""Paper revision F9: apply the year rule to the candidate years and record the input checks.

Year rule (fixed by the user's instruction and the coordinator before any data was looked at; verbatim in the
pre-registration): candidate calendar years in descending order from 2023; 2020 and 2021 excluded (COVID-19
lockdowns); a year qualifies only if (a) ERA5 2 m temperature at 28.50 N 77.25 E for the whole native year, (b) the
DoPT holiday O.M. (Annexure I) transcribed into config/revision_f9_holidays.yaml with the frozen rules, (c) Delhi SLDC monthly
energy for all 12 calendar months from an official SLDC document, transcribed with double readings; the first three
qualifying years are taken.

Writes results/revision/f9/inputs_check.json.  Reads only the F9 input files and the frozen 2023-25 SLDC file
(cross-check of FY 2023-24).

    python scripts/revision_f9_inputs.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import yaml  # noqa: E402

OUT = ROOT / "results" / "revision" / "f9" / "inputs_check.json"
HOL = ROOT / "config" / "revision_f9_holidays.yaml"
SLDC = ROOT / "data" / "delhi_sldc_monthly_f9.csv"
SLDC_FROZEN = ROOT / "data" / "delhi_sldc_monthly_2023_25.csv"
ERA5_META = ROOT / "results" / "revision" / "f9" / "era5_f9_meta.json"
CANDIDATES = (2023, 2022, 2021, 2020, 2019, 2018)
EXCLUDED = {2021: "COVID-19 lockdowns in Delhi (year rule)", 2020: "COVID-19 lockdowns in Delhi (year rule)"}
N_YEARS = 3
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# annual totals printed in the reports (Salient Features / consolidated table), for the FY sum checks
FY_TOTALS = {
    "2018-19": {"printed": 32270.543, "where": "AR 2018-19 p. 62 consolidated table row V (Salient Features p. 14: 32271)"},
    "2019-20": {"printed": 33081.689, "where": "AR 2019-20 p. 54 consolidated table row U (Salient Features p. 13: 33082)"},
    "2021-22": {"printed": 31116.0, "where": "AR 2022-23 p. 20 Salient Features (AR 2021-22 p. 11: 31116)"},
    "2022-23": {"printed": 35050.30, "where": "AR 2023-24 p. 20 Salient Features"},
}
# the other FY months needed for the FY sums (transcribed from the same pages; text layer, not used by the factor)
FY_OTHER_MONTHS = {
    "2018-19": [2633.927, 3415.160, 3820.913, 3682.297, 3532.162, 2923.534, 2500.393, 1837.778, 1997.712],  # Apr-Dec 2018, AR 2018-19 pp. 31-51
    "2019-20": [2294.025, 1904.604, 1692.364],                                                           # Jan-Mar 2020, AR 2019-20 pp. 46-51
    "2021-22": [2240, 2337, 3283, 3723, 3548, 3021, 2654, 1819, 2088],                                   # Apr-Dec 2021, AR 2022-23 p. 13
}


def holidays(year: int) -> list[dict]:
    d = yaml.safe_load(HOL.read_text(encoding="utf-8"))
    return d["holidays"].get(f"delhi_{year}", [])


def sldc(year: int) -> pd.DataFrame:
    s = pd.read_csv(SLDC, comment="#")
    return s[s.calendar_year == year].reset_index(drop=True)


def check_year(year: int, era5: dict) -> dict:
    out = {"year": year}
    e = era5.get("years", {}).get(str(year))
    out["a_era5"] = {"ok": bool(era5.get("passed") and e and e["complete"]), "days": e and e["days"]}
    h = holidays(year)
    wk = [r for r in h if pd.Timestamp(r["date"]).day_name() != r["weekday"]]
    out["b_holidays"] = {"ok": bool(len(h) == 17 and not wk and all(pd.Timestamp(r["date"]).year == year for r in h)),
                         "n": len(h), "weekday_mismatches": wk}
    s = sldc(year)
    ok_c = len(s) == 12 and list(s.month) == list(MONTHS) and s.value_mu.notna().all()
    r1 = pd.to_numeric(s.reading_1, errors="coerce")
    agree_r1 = bool((r1 == s.value_mu).all())
    r2 = pd.to_numeric(s.reading_2.where(s.reading_2 != "overprinted"), errors="coerce")
    agree_r2 = bool(((r2 == s.value_mu) | r2.isna()).all())
    cross = s[s.cross_value.notna()]
    out["c_sldc"] = {"ok": bool(ok_c and agree_r1 and agree_r2), "months": int(len(s)),
                     "reading_1_equals_value": agree_r1, "reading_2_equals_value_where_read": agree_r2,
                     "reading_2_overprinted": int((s.reading_2 == "overprinted").sum()),
                     "cross_checked_months": int(len(cross)),
                     "cross_max_abs_diff_mu": float((cross.value_mu - cross.cross_value).abs().max()) if len(cross) else None,
                     "total_mu": float(s.value_mu.sum())}
    out["qualifies"] = bool(out["a_era5"]["ok"] and out["b_holidays"]["ok"] and out["c_sldc"]["ok"])
    return out


def fy_sums() -> dict:
    s = pd.read_csv(SLDC, comment="#")
    v = {(int(r.calendar_year), r.month): float(r.value_mu) for r in s.itertuples()}
    res = {}
    parts = {"2018-19": FY_OTHER_MONTHS["2018-19"] + [v[(2019, m)] for m in ("Jan", "Feb", "Mar")],
             "2019-20": [v[(2019, m)] for m in MONTHS[3:]] + FY_OTHER_MONTHS["2019-20"],
             "2021-22": FY_OTHER_MONTHS["2021-22"] + [v[(2022, m)] for m in ("Jan", "Feb", "Mar")],
             "2022-23": [v[(2022, m)] for m in MONTHS[3:]] + [v[(2023, m)] for m in ("Jan", "Feb", "Mar")]}
    for fy, x in parts.items():
        tot = round(sum(x), 3)
        res[fy] = {"sum_of_months": tot, **FY_TOTALS[fy], "abs_diff": round(abs(tot - FY_TOTALS[fy]["printed"]), 3)}
    fz = pd.read_csv(SLDC_FROZEN, comment="#")
    fz = fz[(fz.quantity == "energy_mu") & (fz.fy == "2023-24")].set_index(["calendar_year", "month"]).value
    d23 = {m: abs(v[(2023, m)] - float(fz[(2023, m)])) for m in MONTHS[3:]}
    res["fy_2023_24_vs_frozen_file_max_abs_diff"] = max(d23.values())
    return res


def main() -> int:
    era5 = json.loads(ERA5_META.read_text(encoding="utf-8")) if ERA5_META.exists() else {}
    rec = {"rule": "candidate years descending from 2023; 2020 and 2021 excluded (COVID-19); qualify on (a) ERA5 "
                   "native year, (b) DoPT Annexure I transcribed, (c) SLDC 12 calendar months; first three qualifying",
           "candidates": [], "chosen": []}
    for y in CANDIDATES:
        if len(rec["chosen"]) == N_YEARS:
            rec["candidates"].append({"year": y, "status": "not needed (three years already qualify)"})
            continue
        if y in EXCLUDED:
            rec["candidates"].append({"year": y, "status": "excluded", "why": EXCLUDED[y]})
            continue
        c = check_year(y, era5)
        c["status"] = "qualifies" if c["qualifies"] else "fails"
        rec["candidates"].append(c)
        if c["qualifies"]:
            rec["chosen"].append(y)
    rec["fy_sum_checks"] = fy_sums()
    rec["fewer_than_three"] = len(rec["chosen"]) < N_YEARS
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rec, indent=2, default=str), encoding="utf-8", newline="\n")
    print(json.dumps({"chosen": rec["chosen"], "fy": rec["fy_sum_checks"]}, indent=1))
    return 0 if not rec["fewer_than_three"] else 2


if __name__ == "__main__":
    sys.exit(main())
