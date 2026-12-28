# Paper 1010 revision: shortcomings and fix plan (draft for approval)

28 Dec 2026, 10:50. Inputs: `results/revision/e0..e6/report.md` on `revision/integration` (commit 52da17c, tag
`revision-int-cp1`). Experiment freeze: end of 29 Dec. Authors write on 30 Dec; upload on 31 Dec.

The present results stay the **results of record**. Nothing in this plan changes them. A fix is reported as
an **extension, designed after the results were seen**, next to the original result. Tag `revision-int-cp1` is the
fallback: if a fix fails or does not finish by the freeze, the paper uses the current results and states the limitation.

## 0. Ground rules for the fix phase

| # | Rule | Why |
|---|---|---|
| G7 | Every fix is designed only on development data: tune halves, development draws, the SGCC training split. | The test halves of E1, E3, E5, E6a and E4 have been seen. Designing on them and testing on them again would be circular. |
| G8 | Every fix is scored once, on a **fresh sealed test set** drawn after its pre-registration commit (new random stream, new seed, never opened). | This is the only honest way to claim that a fix works. |
| G9 | Pass and fail criteria are written into the pre-registration before the scoring. A fix that fails is reported as failed. | Nothing is made up to satisfy a result. |
| G10 | Frozen engine files are not edited (G4 still applies). New logic goes in `src/revision/` as a layer on top of the frozen engines. | The v2 results stay reproducible. |
| G11 | Where a fix relies on a modelling assumption (for example, inrush decay), a stress test sweeps that assumption until the fix breaks, and the breaking point is reported. | Otherwise a fix that exploits our own model only "works" by construction. |
| G1–G6 | The guard, the heavy queue, v2 only, references from `docs/References` or valid downloaded sources, and no paper prose by Claude. | Unchanged from the original plan. |

## 1. Shortcoming register

Severity: **High** = contradicts what the reviewer asked about; **Med** = weakens a claim; **Low** = a stated limitation.

| ID | Exp | Shortcoming (from the report) | Cause | Comment | Sev. | Fix |
|---|---|---|---|---|---|---|
| S1 | E1 | Transformer inrush false-alarms 30/30 under R1–R3 | Head ρ 2.2–17.8 overlaps the fault range; RMS data carry no 2nd harmonic | 5 | High | F1 |
| S2 | E1 | Capacitor energising false-alarms 13/30 (Cap_675 8/8) | First-sample head current spike above ρ* 2.0 | 5 | High | F1 |
| S3 | E1 | DOL motor starts on small DTs give real dips (3/30) | One DT dips with no head rise; no rule separates this from a fault | 5 | Med | F1 |
| S4 | E1 | Rules cannot lose a fault "by construction": no switch-onto-fault or coincident events in the set | Event set lacks those cases | 5 | High (hidden) | F1 |
| S5 | E1 | RMS model, not EMT; IEEE C37.91 / 242 / 399, IEC 60034-12, IEEE 1036 not read | No EMT tool or paywalled sources | 5 | Low | State; F1 tries open sources |
| S6 | E2 | Event-count check failed (8 < 20): no precision, recall or lead time | The 1.5 pu limit comes soon after 98 °C; one weather year | 2 | Med–High | F5 |
| S7 | E2 | Events already under way at 00:00 are detected trivially; LSTM not shown better than persistence | Forecast starts from the reference state | 2 | Med | F5 |
| S8 | E2 | Uniform growth, no augmentation, system peak used as DT growth | No DT-level source | 2 | Low | State |
| S9 | E3 | Generalisation weak: Jokar update macro AP 0.504 → 0.156 on new families | Detectors learn day shapes; N3 and N4 change *when* theft happens | 1, 4 | High | F3 |
| S10 | E3 | N4 night-only: Jokar update below chance; N3 intermittent ≤ 0.057 AP; deep peak clipping at chance | Day-level features dilute part-day and part-time theft | 1 | High | F3 |
| S11 | E3 | Only the circular fold; one draw of 497 thieves | Plan scope | 1 | Low | F3 (descriptive) |
| S12 | E4 | C1 below chance on real SGCC labels (AUC 0.424); cause not established | Untested: whole-record theft with no onset, label-related missingness, random peers | 1, 3, 4 | High | F4 |
| S13 | E5 | Balance fails on missing DT-days: −56 % at 1 % missing, −619 % at 10 % | A missing DT-day enters as 0 kWh | 3 | High | F2 (fix already pre-registered and tested: +0.7 to +1.5 %) |
| S14 | E5 | Swell false alarms at ≥ 2 % noise; zone flips at 0.1 % noise or one missing DT burst; LL/LLG type flips at 0.2 % | One noisy sample can cross 110 %; zone margin δ 1.75 pp; LL/LLG tolerance 0.10 | 3 | Med | F1 (persistence), F6 (zone and type margins) |
| S15 | E5 | Only independent errors tested (no shared comms outage, CT batch or clock) | Design scope | 3 | Med | F2, F6 |
| S16 | E6a | Load ×1.3: fault 152 head ρ 1.979 < ρ* 2.0; detected late, with no type | ρ is relative to pre-fault load, so higher load means a smaller ratio | 6 | Med | F1 |
| S17 | E6a | Lines ×0.5: zone 91 → 83 | δ was tuned on the frozen line lengths | 6 | Med | F6 |
| S18 | E6a | One topology only (scalings of the same tree) | Scope | 6 | Med–High | F7 (stretch) |
| S19 | all | No field or hardware data | Cannot be done in 4 days | 3 | High | Cannot be fixed; F8 searches public real data |
| S20 | E0 | 20× wording; 28 Oct and 18 Nov dates not in git; data model amended at 00e75cb | Records | – | – | Author decisions (no experiment) |
| S21 | code | v1 defaults (`run_live.py`, `dashboard/trigger.py`, `--dataset`); full suite not re-run after the inj4 copy; ERA5 wording in the final report | Housekeeping | – | Low | Housekeeping |

## 2. Fix packages

### F1: Fault detection and discrimination rules (S1, S2, S3, S4, S14 swell part, S16)

**Idea.** Use the time shape of the 1.5 s records, which the frozen engine ignores. A fault current holds until the
breaker opens; transients do not.
- **R4 persistence:** a ρ, swell or dip criterion must hold for **m consecutive 10 ms samples**, not one. This targets
  the capacitor spike (one sample), single noisy swell samples (E5) and noise.
- **R5 decay:** if the head ρ falls below a fraction q of its first value within T ms (before the breaker operates),
  classify the event as an energising transient, not a fault. Inrush decays with τ ≈ 0.08–0.12 s (Mersen and NPAG
  §16.3); a fault does not.
- **R6 single-DT event:** a dip at exactly one DT, with no head rise and a current rise at that DT, is classed as an
  LV/PQ event, not an 11 kV fault. Check on the fault tune half: does any 11 kV fault dip only one DT?
- **R7 load-aware current criterion (S16):** alarm if ρ ≥ ρ* **or** ΔI ≥ ΔI*. ΔI* is derived from protection physics
  (a stated fraction of the relay pickup Is), not fitted.

**Development data only:** the E1 switching tune half, `faults_tune` and `quiet_tune` of `config/fault_split.yaml`,
and E5's noise seeds re-run on the tune half.

**New sealed test sets (G8):**
1. A fresh switching set: same generator, new stream `revision.f1.switching`, 300 windows.
2. A new **switch-onto-fault** set: a DT or line energised onto an existing fault (inrush and fault current superposed;
   NPAG §16.9.1 names this trade-off) and faults during a motor start. This is the set that can show a rule **losing** a
   fault, which E1 could not.
3. A fresh fault draw (new stream, 200 events), shared with F6.
4. E5-style noise levels on these sets.

**Stress test (G11):** sweep the inrush τ from 0.1 s to 1 s, the inrush severity, and the capacitor transient length, to
find where R4 and R5 break.

**Pre-stated criteria:**
- **Pass:** no fault or switch-onto-fault lost (Wilson upper bound reported), and false alarms per switching type with
  intervals.
- **Report regardless:** the trade-off curve (m, q, T) on development data, with the chosen point fixed before the test.

**What it can claim:** in this RMS model, the time-shape rules separate switching from faults to a stated extent.
**What it cannot claim:** EMT or field behaviour, or protection-grade inrush restraint.

**References:**
- Have: NPAG §16.3 and §16.9; Mersen WP-AFN6; IS 17036.
- Try to fetch: open sources on inrush decay and switch-onto-fault logic.

**Compute and time:** set build and scoring about 1.5 h heavy; 8–10 h wall-clock including verification.

### F2: Balance with missing and correlated meter data (S13, S15)

**Idea.** E5 already pre-registered and tested **skip-and-scale**. It drops missing DT-days and scales each DT's
estimate by its share of observed days, giving +0.7 to +1.5 % error from 1 % to 10 % missing.

Steps:
1. Implement it as a layer on the frozen balance (`src/revision/balance_gaps.py`).
2. Add a data-completeness output (DT-days used, DT-days missing) to the balance result.

**New sealed test (G8):** scenarios E5 did not test, each with fresh seeds:
- correlated outages: several DTs missing on the same days, multi-day blocks, outages concentrated in peak months;
- correlated gain drift (a shared CT batch);
- household-meter gaps combined with DT gaps.

**Pre-stated criterion:** the annual error stays within the stated band, or the failing scenario is reported.

**Compute and time:** light, run outside the queue; 3–4 h wall-clock.

### F3: Theft detection on unseen attack forms (S9, S10, S11)

**Idea.** Injection 4 (N1–N4) becomes **development** data. The test is a new sealed injection 5, built from attack
forms not used in the design.

Steps:
1. **Descriptive first (cheap):** leave-one-family-out on injection 4.
2. **Features aimed at the failure causes:**
   - time-of-day blocks: night-share and peak-share ratios against DT peers (N4, N2);
   - the fraction of days with a downward deviation, instead of a single step (N3).
3. **Fusion fixed in advance, with no weights tuned:** mean rank of C1, Jokar static and Jokar update. Static found 20
   N4 thieves where update found 4.
4. **Injection 5 (sealed):**
   - **New forms:** Zheng Table I **FDI3**, the offset attack (x − γ, floored at 0; not among h1–h6 or N1–N4); further
     forms to be taken from F-DETA (Krishna et al. 2016, Table I) and Bhattacharjee and Das (TDSC 2021, deductive and
     camouflage attacks). Each form is used only if its source defines it.
   - **Re-drawn N1–N4** with new parameters (in-family check).

**Pre-stated criteria:** the E3 metrics (per-family AP against prevalence, macro AP, precision at 1 %, thieves found),
paired against the frozen detectors on injection 5.

**What it cannot claim:** real-world theft. Injection 5 is still synthetic (comment 4 stays partly open).

**Compute and time:** injection 5 archive and engines about 1.5–2 h heavy (E3's resumed run took 53 min for 9 of the 12 archive
months plus the engines); 10–12 h wall-clock.

### F4: Why C1 fails on SGCC (S12)

**Idea.** Diagnose on the **SGCC training split only** (33,898 labelled consumers; the E4 test rows are not touched),
then test once.

1. Test the three causes E4 named:
   - (a) whole-record theft with no onset: the distribution of the best-step position and its t-value among labelled
     thieves against honest consumers;
   - (b) missingness: C1 on masked against imputed data;
   - (c) peers: random groups against groups matched by consumption level.
2. If a cause is supported on the training split, build the matching C1 variant there. Examples: a level-against-peers
   score for theft with no onset; missingness-aware scoring.
3. Score it **once** on the 8,474 E4 test rows. C1 stays unsupervised; the CNN comparison is unchanged.

**Pre-stated:** if no cause is supported on the training split, report that and stop; no variant is scored.

**What it cannot claim:** validation on Indian AMI data.

**Compute and time:** about 1 h heavy (C1 full-data runs); 5–6 h wall-clock.

### F5: Thermal events with more weather years (S6, S7)

**Idea.** The gate failed for lack of events in **one** weather year.

1. Download ERA5 2-m temperature for **2015–2023** at the same grid point (28.50 N, 77.25 E) through the same
   Copernicus CDS API and dataset (`reanalysis-era5-single-levels`); the key is present in `~/.cdsapirc`.
2. Run the frozen thermal model with v2 2024 load × each weather year at the pre-registered alert scale f = 1.387.
   Count the 98 °C events.
3. If the pooled count is ≥ 20, score the **frozen** forecasters (no retrain) with the pre-registered part-3 metrics.
4. **Carry-over fix:** a new pre-registered scoring that counts only events starting ≥ 15 min after the forecast
   origin.

**Stated caveat:** 2024 load combined with other years' temperatures breaks the load-weather link (cooling load). It
is a weather-sensitivity test, not a load forecast.

**Pre-stated:** if the pooled events stay below 20, report the counts only.

**Compute and time:** downloads about 30–60 min (CDS queue); thermal runs and LSTM inference about 1 h heavy;
5–7 h wall-clock.

### F6: Zone and type robustness (S14 zone and type part, S17)

**Idea.**
1. Derive the zone margin δ from the **network model's impedances** by a fixed procedure, instead of a fixed 1.75 pp
   tuned on the frozen line lengths, so that it scales with the line lengths.
2. Add an **ambiguity output**: when the margin is below a noise-derived bound, return a zone set or "LL/LLG", and
   report accuracy together with coverage.

**Data:** develop on the fault tune half. Test on the F1 fresh fault draw, across the E6a line and load variants and
the E5 noise levels (sealed).

**Compute and time:** shares F1's fault simulations; about 1 h heavy; 5–6 h wall-clock.

F1 and F6 change the same engine path, so they are **pre-registered and scored as one final rule set** in one joint
test run.

### F7 (stretch): A second topology (S18)

Steps:
1. Take the IEEE 123-node test feeder (official IEEE PES data) and re-base it to 11 kV.
2. Place DTs by a stated rule.
3. Draw faults with the same generator.
4. Run the **fault engine only**, with frozen parameters (and F1/F6 rules if they pass).

**Go/no-go:** 29 Dec 10:00. It runs only if F1–F6 are through the heavy queue by then. 12–16 h wall-clock; high risk.

### F8: Search for public real event data (S19)

A 2 h desk search for public, licensed, labelled distribution-level event data (µPMU, PQ event sets). Use it only if
the labels and licence allow. Most likely it yields material for the response letter only.

### Cannot be fixed before the deadline: state as limitations

- Hardware or field validation.
- EMT switching studies.
- Real Indian theft labels.
- DT augmentation and uneven growth (E2).
- The paywalled standards.

## 3. Schedule (heavy jobs one at a time)

| When | Work |
|---|---|
| 28 Dec, from approval | Agents in parallel (light): pre-registrations for F1+F6, F2, F3, F4 and F5; F3 leave-one-family-out; F4 training-split diagnosis; F5 ERA5 download; F8 search |
| Heavy queue, in this order | F4 diagnosis runs (~0.5 h) → F1 set builds (switching, switch-onto-fault, faults; ~1.5 h) → F3 injection 5 archive and engines (~2 h) → F5 thermal years (~1 h) → **final scoring runs**: F1+F6 joint, F3, F4, F5 (~1.5 h) |
| 29 Dec, morning | Adversarial verification and one repair round per package; F7 go/no-go at 10:00 |
| 29 Dec, evening | Merge into `revision/integration`, full suite once, strict guard, regenerate `results/revision/reports.html` |
| 30 Dec | Authors write |

Total heavy compute is about 6.5–7.5 h, plus F7 if it goes ahead. Checkpoints: tags `revision-f<n>-cp1`
(pre-registration) and `revision-f<n>-cp2` (results), and the integration fallback `revision-int-cp1`.

## 4. Decisions needed before starting

| # | Decision | Default if not answered |
|---|---|---|
| D6 | Which packages to run | F1+F6, F2, F3, F4, F5, F8; F7 only at the go/no-go |
| D7 | How fixes appear in the paper: as an "extension designed after the results, tested on fresh data", next to the original results, or only as future work | Extension next to the original results |
| D8 | F5: is pairing the 2024 load with other years' weather acceptable, with the caveat stated? | Yes |
| D9 | F1: is a decay rule acceptable, given that it relies on the modelled inrush decay (with the G11 stress test)? | Yes |
