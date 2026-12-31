# F1 + F6 references: what was read, and which value or statement was taken

Access date: 2026-12-28. Page numbers are PDF pages. No new document was downloaded for this package; every source
below is in `docs/References/` (the library) and was read for this package at the page given.

| # | Source | Where | Used for |
|---|---|---|---|
| 1 | Alstom Grid, *Network Protection & Automation Guide* (NPAG), 2011 edition. Local: `docs/References/network-protection-and-automation-guide-book(NPAG).pdf` | §16.3 "Magnetising inrush", PDF p. 274 | Inrush "is a transient condition that occurs primarily when a transformer is energised. It is not a fault condition". Motivation of R5 (a rise that decays is an energising transient) |
| 1 | same | §16.3, PDF p. 275 | "The time constant of the transient has a range between 0.1 second (for a 100kVA transformer) to 1.0 second (for a large unit). As the magnetising characteristic is non-linear, the envelope of the transient current is not strictly of exponential form". Range of the G11 inrush time-constant sweep (0.1 to 1.0 s); the second sentence is the reason R5 tests a decay window by window (fraction q per window) instead of fitting an exponential, and is stated as a limitation |
| 1 | same | §16.9.1 "Time Delay", PDF p. 280 | "because this time delay also delays operation of the relay in the event of a fault occurring at switch-on, the method is no longer used". The trade-off that the switch-onto-fault set is built to expose (a decay or delay rule can delay or lose a fault at switch-on) |
| 1 | same | §16.9.2 "Harmonic Restraint", PDF p. 280 | Protection relays separate inrush by its waveform (second harmonic); the 10 ms RMS record carries no harmonics. Stated limitation: R5 is not protection-grade inrush restraint |
| 1 | same | Chapter 11, PDF p. 186 ("Switch-on-to-Fault (SOTF) protection ... fast tripping in the event of accidental line energisation with maintenance earthing clamps left in position") | Physical case behind the `SOF_LINE` sub-type (the feeder breaker closed onto an existing fault) |
| 1 | same | Chapter 14 (auto-reclose), PDF p. 246 ("for a persistent fault there is only the increased interrupting duty of a switch-on-to-fault trip") | A reclose onto a persistent fault is a switch-on-to-fault trip: second physical case behind `SOF_LINE` |
| 1 | same | Chapter 9, PDF p. 138 ("using a current setting that is only just above the maximum load current") | Overcurrent pickup lies above the maximum load current; with the project rule Is = 1.2 x maximum head load current this gives the R7 increment dI* = Is - Is/1.2 = Is/6 (row 2) |
| 2 | Project relay configuration `config/relay.yaml` (frozen; values from `results/faults_2024/summary.json`, rule X.1) | `is_a` 261.946 A = 1.2 x 218.29 A (maximum head load current); `ef_is_a` 65.49 A (NPAG §9.16, PDF p. 145, as stated in the file) | R7: dI* = Is / 6 = 43.66 A, the smallest current increment that takes the phase element from the maximum load to pickup. Not fitted to data |
| 3 | IS 14697:1999, Table 11, PDF p. 15 (local `docs/References/revision/IS 14697 (1999).pdf`; full citation in `results/revision/e5/references.md` R1) | Class 0.5S percentage-error limit ±0.5 % at 0.05 I_b ≤ I ≤ I_max, PF 1 | Reference noise level σ_ref = 0.5 % for the F6 ambiguity bounds, applied per 10 ms RMS sample as in E5 (mapping of an energy-accuracy class onto sample noise: [our choice], as in E5) |
| 4 | IS 17036 (in the library; thresholds as implemented in the frozen `src/analytics/fault_engine.py`) | Cl. 3.19, 3.23, 3.29 (engine docstring) | 5 % interruption (R2 / R2x dead and re-interrupted), 90 % dip and 110 % swell (R4 applies persistence to these signals unchanged) |
| 5 | E1 switching generator and its sources (`results/revision/e1/references.md`: NPAG §16.3, §19.4, §18.11.3; Mersen WP-AFN6 p. 3; EPRI 1017221 p. 1; Bu et al. 2019 Table II) | as listed there | The fresh switching set and the inrush, motor-start and cold-load parts of the switch-onto-fault set reuse the E1 envelopes and ranges unchanged; they are not re-cited here as new reading |
| 6 | E5 perturbation models (`scripts/revision_e5_common.py`, `results/revision/e5/references.md`) | noise and missing-DT models | Sealed noise and missing-DT runs (new streams) |
| 7 | E6a variants (`src/revision/e6_perturb.py`, `results/revision/e6/references.md`) | lines ×0.5, ×2, load ×1.3, ×0.5 | Sealed variant runs on the fresh fault draw |

## Values without a source ([our choice], fixed in the pre-registration or swept)

- R4 persistence m, R5 window T and fraction q: chosen on development data by the rules written in
  `results/revision/f1/dev/curves.json`; the G11 stress test sweeps the inrush time constant, severity and the
  capacitor transient length against them.
- F6 zone margin: the procedure (Z1 dip ratios on the network model, κ times the smallest zone separation) is ours;
  κ chosen on development data.
- F6 ambiguity bounds: 2 × the 99th percentile of the DT dip error and the 99th percentile of the LL / LLG balance
  error under development noise draws at σ_ref.
- Switch-onto-fault set: the superposition of inrush and fault, the relay time from the fault current alone, one
  inrush severity and time constant for all DTs in `SOF_LINE`, the fault inception time t_f within the motor run-up
  (0.1 s to run-up − 0.1 s).
- G11 grids (τ 0.1–1.0 s, severity 0.25–1.5, capacitor transient 1–12 samples).

## Not read

- IEEE C37.91, IEEE Std 242, IEEE Std 399, IEC 60034-12, IEEE Std 1036 (not freely available; as E1).
- Any source on the RMS envelope of a fault current with DC offset or decaying motor contribution: not looked for in
  the time available. R5's assumption that a fault current does not decay geometrically until it ends without a
  breaker operation is stated as an untested assumption.
