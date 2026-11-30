"""Telemetry contract for Layer 2 (schema version 2.0).

Pydantic v2 models shared by the gateway (producer) and the listener
(validator).  ``schemas/telemetry_v2.json`` is exported from
:class:`Telemetry` by :func:`export_json_schema`; a test regenerates it and
compares, so the file and the models cannot drift.

Conventions
-----------
- Canonical engineering units (V, A, kW, kvar, kVA, kWh, Hz), already scaled.
- Per-phase quantities are objects keyed by phase; phases a meter does not
  have are **omitted**, never zero-filled.  Line-to-line voltages are keyed
  ``ab``/``bc``/``ca`` and present only when both phases are.
- ``t_sim`` is ISO 8601 **with the IST offset +05:30** (simulated Indian
  Standard Time), or ``null`` when the meter has no simulated-time register
  (flag ``NO_SIM_TIME``).
- ``t_*_utc`` are timezone-aware wall-clock UTC.
- NaN / Infinity are rejected (``allow_inf_nan=False``).

Changes from 1.0: signed active/reactive power, energy as u64 in input
registers (stamped at the end of the interval), line-to-line voltage,
apparent power, power factor, load current, role ``bus_virtual``, IST
``t_sim``, and :class:`EventBurst` messages for fault bursts.

Schema 2.1 (Phase 2, 2026-12-01) is **additive**: it adds the consumer-meter (AMI) message
models :class:`AmiProfileBatch`, :class:`AmiDailyBatch`, :class:`AmiEventPush` and
:class:`AmiEventLog`.  Every 2.0 model above is unchanged (``schemas/telemetry_v2.json`` is
byte-identical) and the gateway still stamps 2.0.  The listener accepts ``{2.0, 2.1}``; the AMI
models are exported to ``schemas/ami_v2_1.json``.  Data model per ``config/ami_map.yaml``
(IS 15959-2 objects); the head-end system (``hes.py``) produces them.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal, Optional
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

SCHEMA_VERSION = "2.0"
AMI_SCHEMA_VERSION = "2.1"
SUPPORTED_SCHEMA_VERSIONS = frozenset({SCHEMA_VERSION, AMI_SCHEMA_VERSION})

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "telemetry_v2.json"
AMI_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "ami_v2_1.json"


class MeterRole(StrEnum):
    CONSUMER = "consumer"
    DT = "dt"
    FEEDER_HEAD = "feeder_head"
    # Bus-level aggregate (= sum of the bus's DT meters), kept for Layer 2
    # compatibility; no meter error, not a physical meter.
    BUS_VIRTUAL = "bus_virtual"


class QualityFlag(StrEnum):
    GAP = "GAP"
    NO_SIM_TIME = "NO_SIM_TIME"
    OUT_OF_ORDER = "OUT_OF_ORDER"
    STALE = "STALE"
    ENERGY_DECREASE = "ENERGY_DECREASE"
    SUSPECT_RANGE = "SUSPECT_RANGE"
    PARTIAL_READ = "PARTIAL_READ"
    TORN_READ = "TORN_READ"


class RejectReason(StrEnum):
    MALFORMED_JSON = "MALFORMED_JSON"
    SCHEMA_INVALID = "SCHEMA_INVALID"
    UNSUPPORTED_SCHEMA_VERSION = "UNSUPPORTED_SCHEMA_VERSION"
    UNKNOWN_METER = "UNKNOWN_METER"
    DUPLICATE = "DUPLICATE"
    # Only used when out_of_order_policy = "reject".
    OUT_OF_ORDER = "OUT_OF_ORDER"


class GatewayState(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"


class MeterLinkState(StrEnum):
    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"


# JSON Schema cannot express naive vs aware datetimes; patterns make the
# exported schema enforce it (pydantic enforces it via the types below).
AWARE_ISO = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
IST_ISO = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?\+05:30$"
IST_OFFSET_S = 5 * 3600 + 30 * 60

Phase = Literal["a", "b", "c"]
PhaseOrTotal = Literal["a", "b", "c", "total"]
PhasePair = Literal["ab", "bc", "ca"]


def _require_ist(v: Optional[datetime]) -> Optional[datetime]:
    if v is not None and v.utcoffset().total_seconds() != IST_OFFSET_S:
        raise ValueError("t_sim must carry the IST offset +05:30")
    return v

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)


class Measurements(BaseModel):
    """Measured values.  A key is present only if the register map serves it
    and the read succeeded."""

    model_config = _STRICT

    voltage_v: Optional[dict[Phase, float]] = Field(
        None, description="Line-to-neutral voltage per phase, V")
    voltage_ll_v: Optional[dict[PhasePair, float]] = Field(
        None, description="Line-to-line voltage per phase pair, V (pairs whose "
                          "two phases are both present)")
    current_a: Optional[dict[Phase, float]] = Field(
        None, description="The meter's own load current per phase, A (|S|/|V| "
                          "from the solved power flow)")
    active_power_kw: Optional[dict[PhaseOrTotal, float]] = Field(
        None, description="Active power per phase and total, kW (signed)")
    reactive_power_kvar: Optional[dict[PhaseOrTotal, float]] = Field(
        None, description="Reactive power per phase and total, kvar (signed)")
    apparent_power_kva: Optional[dict[PhaseOrTotal, float]] = Field(
        None, description="Apparent power per phase and total (vector: "
                          "sqrt(P_tot^2 + Q_tot^2)), kVA")
    power_factor: Optional[dict[PhaseOrTotal, float]] = Field(
        None, description="Power factor P/|S| per phase and total (signed)")
    energy_import_kwh: Optional[float] = Field(
        None, description="Cumulative active energy import up to t_sim, kWh "
                          "(stamped at the end of the interval)")
    frequency_hz: Optional[float] = Field(
        None, description="Frequency, Hz (constant 50 Hz in Layer 1)")


class Quality(BaseModel):
    model_config = _STRICT

    flags: list[QualityFlag] = Field(default_factory=list)
    gap_steps: int = Field(0, ge=0, description="Missed simulated steps before this one")


class Telemetry(BaseModel):
    """One meter reading, as published by the gateway."""

    model_config = _STRICT

    schema_version: str = Field(pattern=r"^2\.\d+$")
    feeder_id: str = Field(min_length=1)
    meter_id: str = Field(pattern=r"^m\d{2,}$")
    unit_id: int = Field(ge=1, le=247)
    load_id: str = Field(min_length=1)
    meter_role: MeterRole
    run_id: UUID
    seq: int = Field(ge=0)
    t_sim: Optional[AwareDatetime] = Field(json_schema_extra={"pattern": IST_ISO})
    t_poll_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    t_pub_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    measurements: Measurements
    quality: Quality = Field(default_factory=Quality)

    @field_validator("t_sim")
    @classmethod
    def _t_sim_is_ist(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _require_ist(v)

    def to_wire(self) -> bytes:
        """Compact UTF-8 JSON; absent measurements and phases are omitted."""
        return dumps_compact(self.to_doc())

    def to_doc(self) -> dict:
        doc = self.model_dump(mode="json")
        doc["measurements"] = {k: v for k, v in doc["measurements"].items()
                               if v is not None}
        return doc


class LatencyMs(BaseModel):
    model_config = _STRICT

    poll_to_pub: float
    pub_to_recv: float
    total: float


class IngestInfo(BaseModel):
    model_config = _STRICT

    t_recv_utc: AwareDatetime
    ingest_seq: int = Field(ge=0)
    latency_ms: LatencyMs


class ValidatedTelemetry(Telemetry):
    """Telemetry plus the listener's ``ingest`` block (validated topic)."""

    ingest: IngestInfo


class BurstSamples(BaseModel):
    """Half-cycle RMS samples of one burst, one list per present phase."""

    model_config = _STRICT

    voltage_v: dict[Phase, list[float]]
    current_a: dict[Phase, list[float]]


class EventBurst(BaseModel):
    """One fault-event burst record read from a meter (topic ``.../event``).

    Sample k is at ``t_start + k * sample_interval_ms``.  Values are
    quasi-steady half-cycle RMS (Urms(1/2), IS 17036 Cl. 3.18), not waveforms.
    """

    model_config = _STRICT

    schema_version: str = Field(pattern=r"^2\.\d+$")
    feeder_id: str = Field(min_length=1)
    meter_id: str = Field(pattern=r"^m\d{2,}$")
    unit_id: int = Field(ge=1, le=247)
    load_id: str = Field(min_length=1)
    meter_role: MeterRole
    run_id: UUID
    event_id: int = Field(ge=1)
    t_start: AwareDatetime = Field(json_schema_extra={"pattern": IST_ISO})
    sample_interval_ms: int = Field(gt=0)
    n_samples: int = Field(ge=1)
    v_base_ln_v: float = Field(gt=0)
    samples: BurstSamples
    t_poll_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    t_pub_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})

    @field_validator("t_start")
    @classmethod
    def _t_start_is_ist(cls, v: datetime) -> datetime:
        return _require_ist(v)

    def to_wire(self) -> bytes:
        return dumps_compact(self.model_dump(mode="json"))


class GatewayStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: GatewayState
    run_id: Optional[UUID] = None
    t_utc: AwareDatetime
    # Additive 1.x fields (diagnostics)
    buffer_dropped: Optional[int] = None
    unreachable_meters: Optional[list[str]] = None


class MeterStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: MeterLinkState
    since_utc: AwareDatetime
    last_error: Optional[str] = None


class DlqMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: RejectReason
    detail: str
    topic: str
    t_recv_utc: AwareDatetime
    payload_head: str


# ======================================================================
# Schema 2.1: consumer-meter (AMI) messages -- additive
# ======================================================================

class AmiFlag(StrEnum):
    SUSPECT_RANGE = "SUSPECT_RANGE"      # an impossible value (kept, never clipped)
    PARTIAL_READ = "PARTIAL_READ"        # some meters of the group returned no data in this read


_AMI_VERSION = r"^2\.[1-9]\d*$"
_AMI_METER = r"^c\d{5,}$"


class AmiQuality(BaseModel):
    model_config = _STRICT

    flags: list[AmiFlag] = Field(default_factory=list)
    suspect_meters: list[str] = Field(default_factory=list)
    unreachable_meters: list[str] = Field(
        default_factory=list, description="Meters with no data in the whole read (offline)")


class _AmiWire(BaseModel):
    def to_wire(self) -> bytes:
        return dumps_compact(self.model_dump(mode="json"))


class AmiMeterBlocks(BaseModel):
    """One meter's block-load profile rows of a bulk read (IS 15959-2 Table A2)."""

    model_config = _STRICT

    meter_id: str = Field(pattern=_AMI_METER)
    energy_wh: list[Optional[int]] = Field(
        description="Block energy, kWh import x 1000 (OBIS 1.0.1.29.0.255), integer Wh; null = no data")
    voltage_v: list[Optional[float]] = Field(
        description="Average voltage over the block (OBIS 1.0.12.27.0.255), V; null = no data")


class AmiProfileBatch(_AmiWire):
    """Block-load profiles of one DT group from one scheduled bulk read by the head-end.

    A block is stamped with the END of its capture period (Table A2 note 7): block ``k`` of the batch is
    stamped ``t_first_end + k * interval_min``, and covers the ``interval_min`` before that stamp."""

    model_config = _STRICT

    schema_version: str = Field(pattern=_AMI_VERSION)
    feeder_id: str = Field(min_length=1)
    group_id: str = Field(min_length=1, description="DT name; the head-end's read group")
    run_id: UUID
    read_seq: int = Field(ge=0, description="Per run and group, starts at 0")
    t_first_end: AwareDatetime = Field(json_schema_extra={"pattern": IST_ISO})
    interval_min: int = Field(gt=0)
    n_blocks: int = Field(ge=1)
    meters: list[AmiMeterBlocks] = Field(min_length=1)
    t_read_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    t_pub_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    quality: AmiQuality = Field(default_factory=AmiQuality)

    @field_validator("t_first_end")
    @classmethod
    def _ist(cls, v: datetime) -> datetime:
        return _require_ist(v)


class AmiMeterDaily(BaseModel):
    model_config = _STRICT

    meter_id: str = Field(pattern=_AMI_METER)
    energy_kwh: Optional[float] = Field(
        description="The day's metered energy, kWh (daily load profile, OBIS 1.0.99.2.0.255, "
                    "differenced from the midnight cumulative register); null = no data")


class AmiDailyBatch(_AmiWire):
    """Daily energy of one DT group for one day (read after midnight)."""

    model_config = _STRICT

    schema_version: str = Field(pattern=_AMI_VERSION)
    feeder_id: str = Field(min_length=1)
    group_id: str = Field(min_length=1)
    run_id: UUID
    read_seq: int = Field(ge=0)
    day: date
    meters: list[AmiMeterDaily] = Field(min_length=1)
    t_read_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    t_pub_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    quality: AmiQuality = Field(default_factory=AmiQuality)


class AmiEventPush(_AmiWire):
    """One event push from a consumer meter (IS 15959-2 Table 8: device id, push setup id, meter clock, ESW).

    ``esw`` is the 128-bit Event Status Word (Table 10) as 32 hex digits, exactly as pushed; ``bits`` and
    ``event_ids`` are the head-end's decoding of it.  ``t_rtc`` is the meter's clock at the push (seconds)."""

    model_config = _STRICT

    schema_version: str = Field(pattern=_AMI_VERSION)
    feeder_id: str = Field(min_length=1)
    meter_id: str = Field(pattern=_AMI_METER)
    group_id: str = Field(min_length=1)
    run_id: UUID
    push_setup_obis: str
    t_rtc: AwareDatetime = Field(json_schema_extra={"pattern": IST_ISO})
    esw: str = Field(pattern=r"^[0-9a-f]{32}$")
    bits: list[int]
    event_ids: list[int]
    t_field_utc: Optional[AwareDatetime] = Field(
        None, json_schema_extra={"pattern": AWARE_ISO},
        description="Wall-clock UTC at which the field network sent the push (live runs only; null in batch)")
    t_recv_hes_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    t_pub_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})

    @field_validator("t_rtc")
    @classmethod
    def _ist(cls, v: datetime) -> datetime:
        return _require_ist(v)


class AmiLogEntry(BaseModel):
    model_config = _STRICT

    seq: int = Field(ge=1, description="Per-meter log counter, monotonic")
    event_id: int
    t_event: AwareDatetime = Field(json_schema_extra={"pattern": IST_ISO},
                                   description="Event time at minute resolution (Table A25 note 4)")
    voltage_v: Optional[float] = Field(None, description="Phase voltage captured with the event, V")

    @field_validator("t_event")
    @classmethod
    def _ist(cls, v: datetime) -> datetime:
        return _require_ist(v)


class AmiEventLog(_AmiWire):
    """Event-log entries read from one consumer meter (profile generic 0.0.99.98.e.255)."""

    model_config = _STRICT

    schema_version: str = Field(pattern=_AMI_VERSION)
    feeder_id: str = Field(min_length=1)
    meter_id: str = Field(pattern=_AMI_METER)
    group_id: str = Field(min_length=1)
    run_id: UUID
    entries: list[AmiLogEntry] = Field(min_length=1)
    t_read_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})
    t_pub_utc: AwareDatetime = Field(json_schema_extra={"pattern": AWARE_ISO})


AMI_MODELS = (AmiProfileBatch, AmiDailyBatch, AmiEventPush, AmiEventLog)


def dumps_compact(doc: dict) -> bytes:
    return json.dumps(doc, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def utc_now() -> datetime:
    from datetime import timezone
    return datetime.now(timezone.utc)


def build_json_schema() -> dict:
    schema = Telemetry.model_json_schema(mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://smart-grid-data-analytics/schemas/telemetry_v2.json"
    schema["title"] = f"Telemetry v{SCHEMA_VERSION}"
    return schema


def build_ami_json_schema() -> dict:
    from typing import Union

    from pydantic import TypeAdapter

    schema = TypeAdapter(Union[AmiProfileBatch, AmiDailyBatch, AmiEventPush, AmiEventLog]).json_schema(
        mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://smart-grid-data-analytics/schemas/ami_v2_1.json"
    schema["title"] = f"AMI messages v{AMI_SCHEMA_VERSION}"
    return schema


def export_ami_json_schema(path: Path = AMI_SCHEMA_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_ami_json_schema(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def export_json_schema(path: Path = SCHEMA_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_json_schema(), indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    return path


if __name__ == "__main__":
    print(export_json_schema())
    print(export_ami_json_schema())
