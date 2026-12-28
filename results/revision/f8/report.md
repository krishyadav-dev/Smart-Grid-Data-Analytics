# F8 report: search for public real event data (technical record for the authors)

Status: **completed** (desk search only). Package F8 of `results/final/revision/revision_fix_plan.md`, shortcoming **S19**
("No field or hardware data"), reviewer comment 3. Branch `revision/f8-real-data`. This is a technical record and input for
the authors' response to comment 3; it is not paper or response-letter text.

**Result in one line:** 15 public datasets were opened and read; **none is usable within this revision** under the screening
criteria below (`results.json` `usable_within_revision` = `[]`, `candidates_passing_all_screening_criteria` = `[]`). One
near-qualifier, **OscGrid (C1)**, real 0.4–35 kV substation oscillograms with expert labels that separate operational
switching (including transformer energisation and motor starts) from faults, fails only because its data licence is not
stated (U5) and because only part of the fault engine could be applied to it (U6) (`results.json`
`near_qualifier_failed_criteria` = `["U5", "U6"]`). It is the first future-work item, and the authors may decide to use it
before the freeze (decision D-F8 below).

## 1. What was done

- Searched the web (standard and extended search) on 28 Dec 2026 (under 1 h of wall-clock time, within the 2 h time box), for public field-measured
  distribution-level data that could check one of the engines: labelled fault or switching events (waveform or RMS), real
  theft labels at interval resolution, and distribution-transformer temperature or loading records.
- For every candidate the page, README, API metadata or describing paper was **opened and read**; the fields asked for (name,
  owner, URL, access date, licence, measured quantities, sampling, labels and how they were produced, size, region and
  voltage, engine, effort, caveats) are in `candidates.json`. Citations, URLs and the exact part read are in `references.md`.
- Nothing was downloaded except papers, READMEs and metadata (local copies in `docs/References/revision/f8/`, git-ignored).
  The figshare download of OscGrid was only probed with a 1 kB ranged request to confirm that no login is needed. **No
  oscillogram, label file or measurement of any candidate was opened**, so every candidate is still unseen data for a
  later pre-registered test (G7/G8).
- Small public metadata snapshots that back numbers in this report are committed in `evidence/`.
- `scripts/revision_f8_summary.py` derives `results.json` from `candidates.json`; `tests/test_revision_f8_summary.py` checks
  that they agree.
- Sites that could not be read from this machine are listed in `candidates.json` `searched_not_listed` and are **not**
  counted as candidates (pqmon.epri.com timeout, Kaggle VSB page not readable, ISSDA CER HTTP 403, OEDI TDD2022 page empty,
  the LBNL 26-sag event library with no download location, Grid-India disturbance reports not opened).

## 2. Screening criteria (fixed before classifying; [our choice])

Nothing is scored in F8, so there are no pre-registered pass/fail criteria for a result. The classification into "usable
within this revision" and "future work" uses these criteria (`candidates.json` `screening_criteria_our_choice`):

| # | Criterion |
|---|---|
| U1 | Real measured data (field; laboratory staged tests noted separately) |
| U2 | Distribution level (LV to 35 kV) or the level of the engine it would test |
| U3 | Labels produced independently of the quantity the engine thresholds (expert, operator, inspection, or by experimental design) |
| U4 | Downloadable now without an approval wait (an instant account is noted, not disqualifying) |
| U5 | Licence or terms read, and they allow research use and publication of results |
| U6 | Maps to an input of a frozen engine with about one day of work, so it could be pre-registered and scored before the freeze (end of 29 Dec 2026) |

"Usable within this revision" requires all six (`scripts/revision_f8_summary.py` `passes`: a value passes if it starts with
"yes" or is "n/a"/"done").

## 3. Candidates

Source of every row: `candidates.json` (entry by id); failed criteria from `results.json` `failed_criteria_by_candidate`.

| Id | Dataset (owner) | Measured, sampling | Labels | Level, region | Engine it could test | Access, licence | Fails | Class |
|---|---|---|---|---|---|---|---|---|
| C1 | **OscGrid** (Evdakov et al., Sci Data 2026; figshare) | Substation RPA oscillograms V, I, I0, breaker signals; up to 8 kHz, labelled subset 1,600 Hz | 480 oscillograms annotated by experts at timestamp level: no event / operational switching / abnormal / fault | 0.4–35 kV, Russia | Fault detection; switching discrimination (F1 rules) | Open download (no login); **data licence not stated** (figshare field null; article CC BY-NC-ND) | U5, U6 | Near-qualifier |
| C2 | **GESL** (ORNL, LLNL, PNNL; Wilson et al., IEEE Access 2024) | PMU, PoW (sub-1 kHz to >30 kHz), GridSweep 120 V | >2,500 labelled signatures, provider logs validated by lab experts; PoW classes incl. transformer energization, line switching, blown fuse | US; PMU bulk system; PoW level not stated | Switching discrimination; fault | Account required; site terms not read | U2, U4, U5, U6 | Future work |
| C3 | RTE fault recordings (Presvôts and Prevost 2024) | V and I, 6,400 Hz, 3.28 s | None (all 12,053 are faults, selected on waveform shape) | 90 kV, France | Fault type (labels would have to be derived) | Open; ODbL-1.0; 2 GB | U2, U3, U6 | Future work (low) |
| C4 | LBNL Open µPMU (Stewart et al. 2016) | Phasors, 120 Hz, Oct–Dec 2015 | None | 12.47 kV and 480 V, US campus | False-alarm count on quiet data; noise model | Open; no licence stated; ~130 GB | U3, U5, U6 | Future work |
| C5 | SoCal 28-Bus (Caltech; Xie et al. 2026) | RMS 1 s; 2.5 kHz waveform snapshots every 10 s | Operator switching records during outages | 277/480 V, 2.4 or 16.5 kV, US | DT loading (nameplates); LV outage | Request form + GitHub allow-list; CC BY 4.0; >10 TB | U3, U4, U6 | Future work |
| C6 | EPFL campus PoW (DESL) | V, I at 50 kHz, 2 s | By design: 6 BESS power steps | 20 kV, Switzerland | Non-fault load step (ρ < ρ*) | Open; no licence | U5, U6 | Future work (low value) |
| C7 | MV covered-conductor HIF (Dahlke et al., Sci Data 2026) | 20 kS/s waveforms, Class A PQ, thermal, video | Experimental-factor tags | 13.8 kV, **laboratory**, Brazil | No-dip / high-impedance faults | Open (figshare/Zenodo); data licence not checked | U1, U5, U6 | Future work |
| C8 | Türkiye MV voltage (Serttas, IEEE DataPort) | Hourly p.u. mean/min voltage | Threshold-derived (IEEE 1159) | MV, Türkiye | None directly | **Subscription**; CC BY 4.0 | U3, U4, U6 | Not useful |
| C9 | SGCC (Zheng et al. 2018) | Daily kWh, 1,035 days | 3,615 thieves of 42,372 "explicitly indicated" by SGCC; production undocumented | China, consumers | Theft (C1) | Already used in E4 | U3, U5 | Already used |
| C10 | STEG fraud challenge (Zindi) | Billing invoices (consumption levels, indices) | Client fraud 1/0; production not stated | Tunisia | Theft (billing analogue only) | **Account**; data property of Zindi and host, no redistribution | U3, U4, U5, U6 | Not useful for C1 |
| C11 | ETDataset ETT-small (Zhou et al.) | Oil temperature + 6 unnamed-unit loads, 15 min / 1 h, 2 years | None | China, rating and level not stated | Thermal (top-oil) | Open; CC BY-ND 4.0 | U2, U6 | Future work (low) |
| C12 | Kaggle "Distributed Transformer Monitoring" | V, I per phase, oil, winding-indicator, ambient temperature; 15 min, Jun 2019–Apr 2020 | None | Location and rating not stated on Kaggle | Thermal (IS 2026-7 model vs measured oil) | **Kaggle login**; "Data files © Original Authors" | U1, U2, U4, U5, U6 | Future work |
| C13 | EDF ODAF transformers (IEEE DataPort) | Load, ambient, top-oil, hot-spot, cooling stage | None | 64–570 MVA power transformers, France | Thermal (method only) | **Subscription**; CC BY 4.0 | U2, U4, U6 | Not useful for DTs |
| C14 | NGED LV Load Monitor Data | Per-phase V, I, P, Q, THD at LV busbar and feeders; 10 min | None | UK secondary substations (LV) | DT loading input (no temperature) | 172 of 301 resources registered-only; "WPD Open Data Licence" (text not read) | U4, U5, U6 | Future work |
| C15 | **ESMI** minute-wise voltage (Prayas Energy Group) | Consumer-socket voltage, 1 min, ±4 V, Nov 2014–Dec 2018 | None (zero reading = outage; threshold bands) | **India**, LV 230 V, ~400 locations | LV interruptions, IS 17036 voltage bands | Non-commercial research use with acknowledgement; Harvard Dataverse not reachable from this machine | U3, U4, U6 | Future work |

Counts: candidates read 15 (`results.json` `candidates_read`); sites searched but not readable 6 (`searched_not_listed`);
registration- or subscription-gated C2, C5, C8, C10, C12, C13 (`registration_or_subscription_gated`); Indian candidates
C15 only (`indian_candidates`).

## 4. Usable within this revision

**None** (`results.json` `usable_within_revision` = `[]`). This is an acceptable outcome under the F8 task.

**Near-qualifier C1 (OscGrid).** It meets U1–U4: real field records from RPA terminals in 0.4–35 kV networks, an expert
annotation of 480 oscillograms into no event / operational switching / abnormal / fault (R1 Table 1: 598,303 / 131,593 /
700,169 / 198,011 annotated timestamps), and an open download. It fails:
- **U5:** the figshare record has no licence (`evidence/figshare_28465427_metadata.json` `license` = null; versions 1 and 6
  checked); the CC BY-NC-ND 4.0 notice belongs to the article. Terms would have to be confirmed with the authors or on the
  figshare landing page (HTTP 403 to the fetch tool here).
- **U6 (partial):** the frozen fault engine needs a feeder-head meter plus DT meters on a known feeder. On a single substation
  record only the head-current rule (ρ ≥ ρ*), the IS 17036 dip/swell classification and the F1 rules R4 (persistence) and R5
  (decay) could be applied to a 10 ms RMS series derived from the 1,600 Hz samples; zone location and DT-meter logic cannot.
- Further caveats: mostly fast automatic bus transfer (FABT) records, which contain deliberate supply transfers; the paper's
  Group 1 mixes breaker operations, motor starts and transformer switching (a finer event list may be in `Description.7z`,
  not opened: no 7-Zip on this machine); single-phase ground faults are labelled "abnormal", not "fault", which differs
  from our engine's LG class; labels are segment-level with stated label noise at overlapping events.

**What using it before the freeze would need (for the authors' decision, not designed here):** a pre-registration under
G8 (event-level aggregation of the segment labels, channel mapping, RMS window, which rules are applied, pass/fail
criteria), then one opening of the labelled subset (~137 MB: `Labeled_raw_v1.1.7z` 94.9 MB, `labeled.7z` 42.6 MB,
`evidence/figshare_28465427_metadata.json` `files`). The labelled data are unopened, so they would be a genuinely fresh
set. The result could only be descriptive (single non-Indian substation type, partial engine) and must not be used to
tune F1. Given the freeze at the end of 29 Dec and the queue already carrying F1–F5, the default is **future work**.

## 5. Future work, ranked (`candidates.json` `future_work_ranked`)

1. **C1 OscGrid**: closest match to comment 3 and to S1–S4 (switching versus fault on real records). Confirm the data terms,
   then a pre-registered check of the ρ rule and F1 rules on operational-switching versus fault segments.
2. **C2 GESL**: real labelled transformer-energization, line-switching and fault point-on-wave signatures; needs an account,
   per-record selection and the terms read.
3. **C12 Kaggle DT monitoring**: the only candidate with load, ambient and oil temperature together on a distribution
   transformer; provenance, rating and licence unknown. A third-party README (R20, unverified) reports the oil only about
   2.3 K above ambient in whole degrees, which may make the IS 2026-7 parameters unidentifiable.
4. **C15 ESMI**: the only Indian real distribution-level measurement found (minute voltage at consumer points); useful for
   LV interruption statistics and voltage-band realism, not for the 10 ms fault engine.
5. **C4 LBNL Open µPMU**: false-alarm count of the fault rules on three months of real quiet distribution data.
6. **C5 SoCal 28-Bus**, 7. **C14 NGED LV monitors**: real DT loading for thermal inputs (no temperature), with access steps.
8. **C7** laboratory HIF, 9. **C3** RTE 90 kV, 10. **C11** ETT, 11. **C6** EPFL: low value for these engines.

## 6. Findings per engine

- **Fault and switching discrimination.** Labelled real distribution-level switching-versus-fault records exist publicly
  (C1, C2), both non-Indian, one with unstated data licence and one behind an account. No public Indian 11 kV event record
  set was found. The only open fault waveform set without registration (C3) is 90 kV and unlabelled.
- **Theft.** No public dataset with real, inspection-confirmed theft labels at interval (sub-daily) resolution was found.
  SGCC (C9, daily, already used in E4) remains the only real-label set; STEG (C10) is billing-level with restrictive terms.
  No Indian meter-level theft labels were found.
- **Thermal.** No public distribution-transformer record with documented rating, measured ambient and measured oil or
  winding temperature was found. C12 has the three measured channels but unknown provenance and licence; C11 lacks ambient
  and rating; C13 is large ODAF units behind a subscription; C5 and C14 give real DT loading without temperatures.
- **LV outage / supply quality.** C15 (India, minute voltage) and C5 (operator switching records) could support descriptive
  checks of interruption statistics, not the 10 ms engines.

## 7. Negative or limiting results

- The answer to "is there public real data that would validate the platform within this revision?" is **no**: 0 of 15
  candidates pass all criteria (`results.json` `candidates_passing_all_screening_criteria`).
- Only one Indian candidate (C15), and it carries no event labels and cannot exercise the fault, theft or thermal engines.
- The best candidate for comment 3 (C1) has an unstated data licence; its use would need the authors' confirmation.
- Third-party statements about C11 and C12 (R20) were not verified because no data were downloaded.

## 8. Deviations

- The task names `docs/References/revision/f8/` for downloads. `docs/` in this worktree is a junction to the main checkout's
  git-ignored reference library (read-only by the environment notes). Other packages already keep their sources under
  `docs/References/revision/<pkg>/`, so F8 placed its papers, READMEs and metadata there (about 12 MB, no datasets). Nothing
  there is committed.
- Added `results/revision/f8/evidence/` (42 kB of public metadata snapshots) so that numbers taken from APIs are traceable in
  git, plus `scripts/revision_f8_summary.py` and `tests/test_revision_f8_summary.py`. No frozen file was touched.
- No checkpoint 1 (nothing is scored), as the task allows; the results checkpoint is tag `revision-f8-cp2`.

## 9. Remaining limitations of this search

- Short (under 1 h of wall-clock time) and run through a US web-search tool; Chinese, Russian, Portuguese and Indian-language
  repositories were not searched specifically.
- Sites that block automated clients could not be read (Harvard Dataverse, figshare landing pages, Kaggle pages, ISSDA,
  dfrdb.rte-france.com, pqmon.epri.com); where an API was available it was used instead (figshare, Kaggle, CKAN, GitHub,
  Europe PMC).
- Subscription items (C8, C13) were judged from their landing pages only.
- Licences marked "not read" or "not stated" must be checked before any use; nothing in this report authorises reuse.
