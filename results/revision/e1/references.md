# E1 references (switching events): what was read, and which value was taken

Access date for the downloaded files: 2026-12-28. Downloaded copies are in `docs/References/revision/e1/`
(git-ignored, local only, as `docs/References/README.md` requires). Page numbers are PDF pages.

| # | Source | Where | Value used in E1 |
|---|---|---|---|
| 1 | Alstom Grid, *Network Protection & Automation Guide* (NPAG), 2011 edition. Local: `docs/References/network-protection-and-automation-guide-book(NPAG).pdf` | §16.3 "Magnetising inrush", PDF p. 274 | Inrush "is not a fault condition, and therefore transformer protection must remain stable during the inrush transient"; factors: residual flux (worst case 280 % of normal flux), point on wave, design, system fault level. Used for S1 motivation and for the severity factor being below the worst case |
| 1 | same | §16.3, PDF p. 275 | Time constant of the inrush transient "between 0.1 second (for a 100kVA transformer) to 1.0 second (for a large unit)"; a transient inrush occurs in all phases of a three-phase unit. Used as a check on the implied S1 time constant (0.079–0.123 s) |
| 1 | same | §16.9.1–16.9.2, PDF p. 280 | Time-delay restraint "delays operation of the relay in the event of a fault occurring at switch-on"; harmonic restraint: "only the second harmonic is used"; "Normal fault currents do not contain second or other even harmonics". Used in the report's discussion of why RMS ρ cannot separate inrush (after results) |
| 1 | same | §19.4 "Start/stall protection", PDF p. 353 | DOL starting current "4-8 times full-load current"; "normal in protection practice to assume that the motor current remains constant throughout the starting period"; star-delta line current 1/3 of the DOL current. S2 k range and envelope |
| 1 | same | Table 19.2, PDF p. 362 | Example motor: start time 4 s at 100 % voltage, 5.5 s at 80 % voltage (HV motor). Context only for the S2 run-up range, which stays [our choice] |
| 1 | same | §18.11.3 "Capacitor protection", PDF p. 343 | Capacitor switch-on inrush "can reach peak values of around 20 times normal current". Upper end of the S3 k_cap range |
| 1 | same | Chapter 23 table of power-quality causes, PDF p. 426 | Voltage dips: "switch on of large loads"; voltage surges and overvoltage: "capacitor switching"; rapid voltage change: "motor starting", "transformer tap changing". Context: these switching events are named PQ causes |
| 2 | M. Lang, D. Komm, *Reducing Arc Flash Energies on Transformer Secondaries*, Mersen white paper WP-AFN6. https://ep-ca.mersen.com/sites/mersen_ca/files/2019-10/WP-AFN6-Reducing-Arc-Flash-Energies-on-Transformer-Secondaries.pdf | "Transformer Characteristics", PDF p. 3 | Magnetising inrush "can reach near 25 times the full load amps in the first ½ cycle"; the primary device must pass "25 times full load amps for 0.01 second" and "8 to 12 times full load amps for 0.1 seconds ... as suggested by the IEEE Buff Book" (their ref. 2: Buff Book Section 10.8.3.3). S1 envelope points. The IEEE Buff Book (IEEE Std 242) itself was **not** read (not freely available); it is cited only through this document |
| 3 | EPRI, *DPQ Event: Back-to-Back Capacitor Switching*, EPRI product 1017221 (public download). https://restservice.epri.com/publicdownload/000000000001017221/0/Product | PDF p. 1 | "When an isolated capacitor bank is energized ... The maximum voltage transient in this situation is two per unit." Bound behind the S3 overshoot range |
| 4 | F. Bu, K. Dehghanpour, Z. Wang, Y. Yuan, *A Data-Driven Framework for Assessing Cold Load Pick-up Demand in Service Restoration*, arXiv:1810.05734v2 [eess.SY], 3 Jul 2019 (the authors' IEEE Transactions on Power Systems paper; the journal volume and pages were not checked). https://arxiv.org/pdf/1810.05734 | Table I (19 outages, 33–136 min, 25.5–39.0 °C) and Table II "Feeder CLPU demand ratio" | CLPU demand ratio (undiversified / diversified feeder demand at restoration) between 1.28 and 3.50 across the three estimators (LS-SVM 1.41–3.43). S4 and S5-block m range |
| 5 | ABB, *Solution Guide: Motor Starting Solutions*, 1SFC100125C0346 en A, 2025. https://library.e.abb.com/public/86d98d43ec394d63841658bf28be428c/1SFC100125C0346_en_A_Solution%20Guide_%20Motor%20Starting%20Solutions.pdf | DOL section, PDF p. 11 | "Some utilities restrict DOL starting for motors rated at 5.5 kW / 7.5 hp or higher". Context for the S2 starter mix (DOL / star-delta); the 15–75 kW range itself stays [our choice] |
| 6 | GETCO/E/TS-XMER/R13 (2017). Local: `docs/References/GETCO 66kV Power Transformer Spec R13 2017.pdf` | Data sheet A1 item 12, p. 28 (as indexed in `docs/References/README.md`) | OLTC step 1.25 %. S5 tap step (the model's `tap_step_percent` is 1.25) |
| 7 | Frozen project inputs | `config/layer3_params_v2.yaml` (ρ\* 2.0), `config/relay.yaml`, `config/fault_split.yaml`, `results/faults_2024_v2/fault_events.parquet`, `results/year_2024_v2/` cache, `config/lv_devices_v2.csv` (circuits per DT) | Engine, relay, split, labels, pre-event states, S5-block share |

## Not found / not read (values that stay [our choice] and are swept)

- IEEE Std C37.91, IEEE Std 242 (Buff Book), IEEE Std 399 (Brown Book), IEC 60034-12, IEEE Std 1036: not freely
  available; not read; not cited directly. The plan's "k 6–12" was replaced by the Mersen points (25× at 0.01 s,
  8–12× at 0.1 s), which cite the Buff Book.
- Locked-rotor (starting) power factor of LV motors: no source found in the library or in the open documents read.
  S2 `pf_start` 0.2–0.5 is [our choice].
- Motor run-up time of LV motors: S2 2–10 s is [our choice] (plan E1); NPAG gives a single HV example (4 s).
- Motor size on a DT's LV side (15–75 kW, plan E1), FLC factor η·cosφ = 0.8 and running pf 0.85: [our choice].
- Inrush severity relative to the fuse-withstand design points (s 0.25–1.0), purely reactive inrush, balanced over
  phases: [our choice].
- Mapping of the capacitor transient onto one 10 ms RMS sample (overshoot o 0–0.2 on the first sample; head current
  |I| + k_cap·I_rated on the first sample): [our choice].
- Cold-load pickup held constant over the 60 s record: [our choice] (Bu et al. Fig. 5 shows the overshoot over hours).
- Block-load share = 1 / (circuits of the DT): [our choice].
- Guard gap of 60 s between windows, every physical meter writing a record for every window: [our choice].
