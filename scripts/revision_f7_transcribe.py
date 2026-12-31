"""F7: transcribe the official IEEE 123-node test feeder package into src/revision/f7_ieee123_data.py.

Sources (local, git-ignored; docs/References/revision/f7/, see results/revision/f7/references.md):

- ``feeder123.zip`` (IEEE PES DSAS test feeder page, feeder123.zip) unpacked to ``feeder123/feeder123/``;
  its ``.xls`` tables were converted cell by cell to ``csv/<file>__Sheet1.csv`` (xlrd, no edits) and the
  ``.doc`` to ``ieee123_letterhead.txt`` (antiword, no edits).
- ``sc.zip`` (IEEE PES DSAS "Short Circuit Test Case") unpacked to ``shortcircuit/``: the short-circuit
  results ``SCSTDS 123BUS.TXT`` and Kersting & Shirek, "Short Circuit Analysis of IEEE Test Feeders"
  (``06281539.pdf``), which states the equivalent source impedance used for the 13- and 123-node feeders.

The module is generated, never edited by hand.  ``--check`` regenerates it in memory and compares it
with the committed file (exit 1 on any difference).

    python scripts/revision_f7_transcribe.py            # write the module
    python scripts/revision_f7_transcribe.py --check    # compare
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import pprint
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "docs" / "References" / "revision" / "f7"
CSV = REF / "csv"
TXT = REF / "ieee123_letterhead.txt"
SC_TXT = REF / "shortcircuit" / "Short Circuit Test Case" / "SCSTDS 123BUS.TXT"
OUT = ROOT / "src" / "revision" / "f7_ieee123_data.py"


def _rows(name: str) -> list[list[str]]:
    with open(CSV / f"{name}__Sheet1.csv", encoding="utf-8", newline="") as f:
        return [r for r in csv.reader(f)]


def _node(x: str) -> str:
    return str(int(float(x)))


def lines() -> list[tuple]:
    out = []
    for r in _rows("line data")[3:]:
        if r and r[0].strip():
            out.append((_node(r[0]), _node(r[1]), float(r[2]), int(float(r[3]))))
    return out


def config_phases() -> dict:
    out = {}
    for r in _rows("config data")[4:]:
        if r and r[0].strip():
            out[int(float(r[0]))] = "".join(sorted(p.lower() for p in r[1].split() if p in "ABC"))
    for r in _rows("UG configuration data")[3:]:
        if r and r[0].strip():
            out[int(float(r[0]))] = "".join(sorted(p.lower() for p in r[1].split() if p in "ABC"))
    return out


def config_matrices() -> dict:
    """{config: (Z upper triangle ohm/mile as complex, B upper triangle uS/mile)} from the .doc text."""
    t = TXT.read_text(encoding="utf-8", errors="replace").splitlines()
    out = {}
    i = 0
    while i < len(t):
        m = re.match(r"\s*Configuration (\d+):", t[i])
        if not m:
            i += 1
            continue
        cfg = int(m.group(1))
        block = [ln for ln in t[i + 1:i + 14] if ln.strip()]
        num = [[float(x) for x in re.findall(r"-?\d+\.\d+", ln)] for ln in block]
        num = [n for n in num if n]
        z1, z2, z3, b1, b2, b3 = num[:6]
        z = (complex(z1[0], z1[1]), complex(z1[2], z1[3]), complex(z1[4], z1[5]),
             complex(z2[0], z2[1]), complex(z2[2], z2[3]), complex(z3[0], z3[1]))
        b = (b1[0], b1[1], b1[2], b2[0], b2[1], b3[0])
        out[cfg] = (z, b)
        i += 1
    return out


def spot_loads() -> dict:
    out = {}
    for r in _rows("spot loads data")[4:]:
        if not r or not r[0].strip() or r[0].strip() == "Total":
            continue
        conn, model = r[1].split("-")
        v = [float(x) for x in r[2:8]]
        out[_node(r[0])] = (conn, model, (v[0], v[2], v[4]), (v[1], v[3], v[5]))
    return out


def spot_load_totals() -> tuple:
    for r in _rows("spot loads data"):
        if r and r[0].strip() == "Total":
            v = [float(x) for x in r[2:8]]
            return (v[0], v[2], v[4]), (v[1], v[3], v[5])
    raise ValueError("no Total row")


def capacitors() -> dict:
    out = {}
    for r in _rows("cap data")[4:]:
        if r and r[0].strip() and r[0].strip() != "Total":
            out[_node(r[0])] = tuple(float(x) if x.strip() else 0.0 for x in r[1:4])
    return out


def switches() -> list[tuple]:
    out = []
    for r in _rows("switch data")[3:]:
        if r and r[0].strip():
            out.append((_node(r[0]), _node(r[1]), r[2].strip()))
    return out


def transformers() -> dict:
    out = {}
    for r in _rows("Transformer Data")[3:]:
        if r and r[0].strip():
            out[r[0].strip()] = {"kva": float(r[1]), "kv_high": r[2].strip(), "kv_low": r[3].strip(),
                                 "r_pct": float(r[4]), "x_pct": float(r[5])}
    return out


def regulators() -> dict:
    out, cur = {}, None
    for r in _rows("Regulator Data")[2:]:
        if not r or not r[0].strip():
            continue
        key = r[0].strip().rstrip(":").strip()
        vals = [x.strip() for x in r[2:] if x.strip()]
        if key == "Regulator ID":
            cur = int(float(vals[0]))
            out[cur] = {}
            continue
        out[cur][key] = vals if len(vals) > 1 else (vals[0] if vals else "")
    return out


def published_taps() -> dict:
    """{regulator node pair: {phase: tap}} from the 'VOLTAGE REGULATOR DATA' page of the .doc text."""
    t = TXT.read_text(encoding="utf-8", errors="replace").splitlines()
    out, cur = {}, None
    for i, ln in enumerate(t):
        m = re.match(r"\s*(\d+)\s+(RG\d)\s+(\d+)\s+(\d+)\s+Phase", ln)
        if m:
            cur = m.group(2)
            out[cur] = {"node": m.group(1), "seg": m.group(3), "taps": {}}
            continue
        m = re.match(r"\s+([123])\s+(\d+\.\d+)\s+(\.?\d*\.?\d+)\s+(\.?\d*\.?\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s*$", ln)
        if m and cur:
            tap = int(t[i + 1].strip())
            out[cur]["taps"]["abc"[int(m.group(1)) - 1]] = tap
        if "R A D I A L  P O W E R" in ln and out:
            break
    return out


def voltage_profile() -> dict:
    """{node: (|Va|, |Vb|, |Vc|) pu, None where the phase is absent} from the VOLTAGE PROFILE pages."""
    t = TXT.read_text(encoding="utf-8", errors="replace").splitlines()
    out = {}
    on = False
    for ln in t:
        if "V O L T A G E   P R O F I L E" in ln:
            on = True
            continue
        if "VOLTAGE REGULATOR DATA" in ln:
            break
        if not on or "|" not in ln:
            continue
        parts = ln.split("|")
        name = parts[0].strip()
        if not name or name.startswith("NODE") or name.startswith("_"):
            continue
        mags = []
        for seg in parts[1:4]:
            m = re.match(r"\s*(\.?\d*\.\d+)\s+at", seg)
            mags.append(float(m.group(1)) if m else None)
        out[name] = tuple(mags)
    return out


def flow_summary() -> dict:
    t = TXT.read_text(encoding="utf-8", errors="replace").splitlines()
    i0 = next(i for i, ln in enumerate(t) if "R A D I A L  F L O W  S U M M A R Y" in ln)
    blk = t[i0:i0 + 60]

    def first(label, after):
        j = next(k for k, ln in enumerate(blk) if after in ln)
        ln = next(x for x in blk[j:] if x.strip().startswith(label))
        return [float(x) for x in re.findall(r"-?\d*\.\d+", ln)]

    return {"input_kw": first("kW", "SYSTEM"), "input_kvar": first("kVAr", "SYSTEM"),
            "losses_kw": first("kW", "LOSSES"), "losses_kvar": first("kVAr", "LOSSES")}


def sc_results() -> dict:
    """{bus: {fault: {phase: (max A, min A)}}} from SCSTDS 123BUS.TXT (bolted max; 20 ohm min)."""
    t = SC_TXT.read_text(encoding="utf-8", errors="replace").splitlines()
    out, bus, cols = {}, None, None
    for ln in t:
        m = re.match(r"^(\S+)\s+L-G\s+A-B", ln)
        if m:
            bus = m.group(1)
            cols = ln.split()[1:]
            out[bus] = {c: {} for c in cols}
            continue
        m = re.match(r"^\s*Ph-([ABC]) (Max|Min)\s*,(.*)$", ln)
        if m and bus:
            vals = [float(x) for x in m.group(3).split(",") if x.strip()]
            for c, v in zip(cols, vals):
                d = out[bus][c].setdefault(m.group(1).lower(), [None, None])
                d[0 if m.group(2) == "Max" else 1] = v
    return {b: {c: {p: tuple(v) for p, v in d.items() if v[0]} for c, d in f.items()}
            for b, f in out.items()}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def render() -> str:
    pp = lambda x: pprint.pformat(x, width=110, sort_dicts=True)  # noqa: E731
    zips = {n: sha256(REF / n) for n in ("feeder123.zip", "sc.zip")}
    parts = [
        '"""IEEE 123-node test feeder, official IEEE PES DSAS data (GENERATED; do not edit).\n\n'
        "Generated by scripts/revision_f7_transcribe.py from the local, git-ignored copies in\n"
        "docs/References/revision/f7/ (citations and URLs: results/revision/f7/references.md):\n"
        "feeder123.zip (line, config, spot load, capacitor, switch, regulator and transformer tables;\n"
        "the 'IEEE 123 Node Test Feeder' document with the impedance matrices and the published power flow)\n"
        "and sc.zip (Short Circuit Test Case: SCSTDS 123BUS.TXT and Kersting & Shirek's paper).\n"
        "Units as published: ohm/mile, uS/mile, feet, kW / kvar, pu, A.  Phase order (a, b, c).\n"
        '"""\n',
        f"ZIP_SHA256 = {pp(zips)}\n",
        "V_PRIMARY_KV = 4.16          # Transformer Data: Substation 115 - D / 4.16 Gr-W\n",
        "FREQUENCY_HZ = 60.0\n",
        "# (from, to, length ft, config) -- 'line data.xls'\n",
        f"LINES = {pp(lines())}\n",
        "# config -> phases present -- 'config data.xls', 'UG configuration data.xls'\n",
        f"CONFIG_PHASES = {pp(config_phases())}\n",
        "# config -> (Z upper triangle aa, ab, ac, bb, bc, cc in ohm/mile, B upper triangle in uS/mile)\n"
        "# -- document 'Impedances' section\n",
        f"CONFIG_MATRICES = {pp(config_matrices())}\n",
        "# node -> (connection Y/D, model, (kW a, b, c), (kvar a, b, c)); delta Ph-1/2/3 = AB/BC/CA\n"
        "# -- 'spot loads data.xls' (node 4 is published as model 'PR')\n",
        f"SPOT_LOADS = {pp(spot_loads())}\n",
        f"SPOT_LOAD_TOTALS = {pp(spot_load_totals())}\n",
        "# node -> (kvar a, b, c) -- 'cap data.xls'\n",
        f"CAPACITORS = {pp(capacitors())}\n",
        "# (node A, node B, normal state) -- 'switch data.xls'\n",
        f"SWITCHES = {pp(switches())}\n",
        f"TRANSFORMERS = {pp(transformers())}\n",
        f"REGULATORS = {pp(regulators())}\n",
        "# published power flow: regulator taps, voltage profile (pu, None = phase absent), summary\n",
        f"PUBLISHED_TAPS = {pp(published_taps())}\n",
        f"VOLTAGE_PROFILE = {pp(voltage_profile())}\n",
        f"FLOW_SUMMARY = {pp(flow_summary())}\n",
        "# Kersting & Shirek, 'Short Circuit Analysis of IEEE Test Feeders' (sc.zip, 06281539.pdf), p. 4,\n"
        "# eq. (15) and 'Short Circuit Study Assumptions': equivalent system at 115 kV for the 13- and\n"
        "# 123-node feeders; balanced 115 kV source, regulators on unity taps with zero impedance, shunt\n"
        "# capacitors neglected, load current neglected, fault impedance zero.\n",
        "SC_SOURCE_KV = 115.0\n",
        "SC_Z1_OHM = complex(0.7673, 4.7852)\n",
        "SC_Z0_OHM = complex(0.3474, 8.5180)\n",
        "# bus -> fault -> phase -> (max A bolted, min A with 20 ohm) -- SCSTDS 123BUS.TXT\n",
        f"SC_RESULTS = {pp(sc_results())}\n",
    ]
    return "\n".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    text = render()
    if a.check:
        ok = OUT.read_text(encoding="utf-8") == text
        print("transcription check:", "OK" if ok else "MISMATCH")
        return 0 if ok else 1
    OUT.write_text(text, encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
