# E6a sources

No new document was downloaded for E6a. Every value is either a frozen project value (with the source recorded in the
code or config it comes from) or a swept assumption labelled [our choice]. The sources below are in the project's
reference library (`docs/References/`, git-ignored, local only) and were read for this experiment on 2026-12-28 from
their text layer (`pdftotext -layout`, PDF page numbers).

| Value used in E6a | Source | Location | What it supports |
|---|---|---|---|
| Relay current setting must be above the maximum load current and operate for the minimum fault current | Alstom Grid, *Network Protection & Automation Guide* (NPAG), 2011 | §9.10, PDF p. 138 | Why the pickup checks (Is > max load; remote margin) are recorded for every variant |
| EF pickup 30 % of full-load current (lower end of the typical 30–40 %) | NPAG 2011 | §9.16, PDF p. 145 | `relay_v2peak` EF = 0.30 × 177.28 A = 53.18 A (same rule as `faults.EF_FACTOR`) |
| IEC standard inverse t = TMS × 0.14 / (I_r^0.02 − 1) | NPAG 2011 | §9.4, Table 9.1, PDF p. 134 | Relay curve of every variant (unchanged) |
| A relay set at TMS = 0.1 in a worked grading example | NPAG 2011 | PDF p. 156 | Context for the frozen TMS 0.1; the project's own note in `config/relay.yaml` ("NPAG worked example p. 158; verify") could not be confirmed on p. 158 from the text layer, so the frozen TMS stays "verify" |
| TMS settable in steps of 0.025 on an older relay; historical maximum TMS 1.2 | NPAG 2011 | PDF p. 166 (steps of 0.025); PDF p. 156 (maximum 1.2) | TMS 0.05 and 0.2 are settable values. Their choice is [our choice] (plan), not a sourced range |
| 66 kV equipment 31.5 kA; planning fault level ≤ 80 % → 25.2 kA | CEA *Manual on Transmission Planning Criteria* (with Amendment-I), 2025 | §5.1.5, PDF p. 35 (reference index, verified location) | Frozen source level (`stage_b.GRID_IK_MAX_KA`); the +50 % variant (37.8 kA) exceeds the 31.5 kA rating and is a stress case |
| Is factor 1.2 × the year's highest feeder-head load current | Project rule X.1 (`src/data_source/faults.py` `IS_FACTOR`; `config/relay.yaml` header) | – | `relay_v2peak` Is = 1.2 × 177.28 A = 212.73 A. NPAG p. 140's 1.05–1.3 is a pick-up tolerance, not a design factor (reference index), so the 1.2 itself has no external source |

Swept assumptions without a source (labelled [our choice], from the plan): line lengths × 0.5 and × 2; source
short-circuit level ± 50 %; pre-fault load × 0.5 and × 1.3; TMS 0.05 and 0.2; the OLTC re-settling rule (frozen
controller, at most 40 moves).
