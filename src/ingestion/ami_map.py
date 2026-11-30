"""AMI data-model map and consumer roster (schema 2.1, Layer 2 side).

``config/ami_map.yaml`` is the source of truth for the consumer-meter objects (OBIS codes of IS 15959-2),
their wire encoding and the Event Status Word.  ``config/consumer_roster_v2.csv`` is the head-end's meter
index: meter id, household, DT and bus (the utility's consumer indexing; no LV phase, owner decision of
2026-10-27).  Both Layer 1's AMI field process and Layer 2's head-end system read them through this module,
so there is one definition of the wire encoding.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

from .config import CONFIG_DIR, resolve

DEFAULT_AMI_MAP = CONFIG_DIR / "ami_map.yaml"
DEFAULT_ROSTER = CONFIG_DIR / "consumer_roster_v2.csv"

U16_MISSING = 0xFFFF
CHECKED_ENCODINGS = ("energy_wh", "voltage_v", "daily_energy_kwh")


@dataclass(frozen=True)
class AmiMap:
    raw: dict
    interval_minutes: int
    id_prefix: str
    energy_scale: float
    voltage_scale: float
    esw_push_bits: tuple[int, ...]
    bit_last_gasp: int
    bit_first_breath: int
    capacity_power: int
    capacity_other: int
    events: dict[int, dict]
    esw_bits: dict[int, dict]

    @classmethod
    def load(cls, path: str | Path = DEFAULT_AMI_MAP) -> "AmiMap":
        raw = yaml.safe_load(resolve(path).read_text(encoding="utf-8"))
        enc = raw["encoding"]
        for k in CHECKED_ENCODINGS:
            if k not in enc:
                raise ValueError(f"ami_map.yaml: encoding.{k} missing")
        if enc["energy_wh"]["missing"] != U16_MISSING or enc["voltage_v"]["missing"] != U16_MISSING:
            raise ValueError("ami_map.yaml: the u16 'no data' sentinel must be 65535")
        bits: dict[int, dict] = {}
        for grp in raw["esw_bits"].values():
            bits.update({int(b): v for b, v in grp.items()})
        log = raw["event_log"]
        return cls(raw=raw, interval_minutes=int(raw["interval_minutes"]), id_prefix=str(raw["id_prefix"]),
                   energy_scale=float(enc["energy_wh"]["scale"]), voltage_scale=float(enc["voltage_v"]["scale"]),
                   esw_push_bits=tuple(int(b) for b in raw["esw_push_bits"]),
                   bit_last_gasp=int(raw["esw_bit_last_gasp"]), bit_first_breath=int(raw["esw_bit_first_breath"]),
                   capacity_power=int(log["capacity_power_on_off"]), capacity_other=int(log["capacity_other"]),
                   events={int(k): v for k, v in log["events"].items()}, esw_bits=bits)

    @property
    def schema_version(self) -> str:
        return str(self.raw["schema_version"])

    @property
    def interval_s(self) -> int:
        return self.interval_minutes * 60

    def meter_id(self, household: str) -> str:
        """c00001 for hh_00001."""
        return self.id_prefix + household.rsplit("_", 1)[-1]

    def decode_esw(self, esw: int) -> list[int]:
        """Set bits of an Event Status Word, ascending."""
        return [b for b in range(128) if (esw >> b) & 1]

    def esw_event_ids(self, esw: int) -> list[int]:
        """Event ids named by the set bits.  A bit with an occurrence/restoration pair names its first id when
        the bit is set; Last Gasp (85) and First Breath (86) each name one id (101, 102)."""
        out: list[int] = []
        for b in self.decode_esw(esw):
            ids = self.esw_bits.get(b, {}).get("event_ids", [])
            if ids:
                out.append(int(ids[0]))
        return out


@dataclass
class AmiRoster:
    """Head-end meter index (config/consumer_roster_v2.csv)."""

    meter_ids: list[str]
    household: dict[str, str]
    dt: dict[str, str]
    bus: dict[str, str]
    groups: dict[str, list[str]] = field(default_factory=dict)       # dt name -> meter ids, roster order

    @classmethod
    def load(cls, path: Optional[str | Path] = None) -> "AmiRoster":
        p = resolve(path) if path else DEFAULT_ROSTER
        ids, hh, dt, bus = [], {}, {}, {}
        with p.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                m = row["meter_id"]
                ids.append(m)
                hh[m], dt[m], bus[m] = row["household"], row["dt"], row["bus"]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{p}: duplicate meter ids")
        groups: dict[str, list[str]] = {}
        for m in ids:
            groups.setdefault(dt[m], []).append(m)
        return cls(ids, hh, dt, bus, groups)

    def __len__(self) -> int:
        return len(self.meter_ids)

    def group_of(self, meter_id: str) -> Optional[str]:
        return self.dt.get(meter_id)
