# F7 references (IEEE 123-node feeder as a second topology)

Every source below was downloaded and read for this package on 28 Dec 2026 and stored, unmodified, in
`docs/References/revision/f7/` (git-ignored, copyrighted material is not committed). Derived plain-text / CSV copies
sit next to them (`csv/`, `ieee123_letterhead.txt`); they were produced by `xlrd` (cell values, no edits) and
`antiword`, and are what `scripts/revision_f7_transcribe.py` parses.

| # | Source | URL (accessed 28 Dec 2026) | File, SHA-256 | What was used (exact place) |
|---|---|---|---|---|
| 1 | IEEE PES Distribution System Analysis Subcommittee (DSAS), Distribution Test Feeders, "Resources" page | https://cmte.ieee.org/pes-testfeeders/resources/ | – | The page that links the official feeder packages (the 123-node zip and the Short Circuit Test Case zip) |
| 2 | IEEE PES DSAS, *IEEE 123 Node Test Feeder* data package (`feeder123.zip`; zip dated 3 Feb 2014; document "IEEE 123 Node Test Feeder", power-flow run dated 24 Jun 2004) | https://cmte.ieee.org/pes-testfeeders/wp-content/uploads/sites/167/2017/08/feeder123.zip | `feeder123.zip`, 7aaddc0ccf3f282a340fdcbc3638a50f9654aab52b3dac026079b1da5b452d9b | `line data.xls` (118 segments: node A, node B, length ft, config); `config data.xls` (overhead configs 1–11: phasing, conductors, spacing ID); `UG configuration data.xls` (config 12); `spot loads data.xls` (85 loads, model, kW / kvar per phase, totals 1420/915/1155 kW, 775/515/630 kvar); `cap data.xls` (83: 200/200/200 kvar; 88, 90, 92: 50 kvar on A, B, C); `switch data.xls` (closed 13-152, 18-135, 60-160, 61-610, 97-197, 150-149; open 250-251, 450-451, 54-94, 151-300, 300-350); `Regulator Data.xls` (RG1 150-149: bandwidth 2.0 V, PT 20, CT 700, R 3.0 V, X 7.5 V, voltage level 120 V; RG2 9-14; RG3 25-26; RG4 160-67); `Transformer Data.xls` (substation 5000 kVA, 115 kV D / 4.16 kV Gr-W, R 1 %, X 8 %; XFM-1 150 kVA 4.16/0.48 kV); document `IEEE 123 Node Test Feeder Letterhead.doc`: section "Impedances" (Z in ohm/mile and B in µS/mile for configs 1–12, text lines 45–181 of `ieee123_letterhead.txt`), "Power-Flow Results" (radial flow summary: input 3620.498 kW, losses 95.611 kW; voltage profile; regulator data with published taps RG1 7, RG4 8/1/5, RG3 0/−1, RG2 −1; text lines 182–590) |
| 3 | IEEE PES DSAS, *Short Circuit Test Case* package (`Short-Circuit-Test-Case.zip`) | https://cmte.ieee.org/pes-testfeeders/wp-content/uploads/sites/167/2017/08/Short-Circuit-Test-Case.zip | `sc.zip`, 33a0a69050eb5b9645588e9e59f122d0bed8d3e5b08f7ae749cc5c1bc0804a1b | `SCSTDS 123BUS.TXT` (short-circuit currents in A at every bus and for L-G, A-B, A-B-G, A-C, A-C-G, B-C, B-C-G, A-B-C, A-B-C-G; "Max" = bolted, "Min" = 20 Ω; run dated 24 Aug 2011): the reference of the short-circuit check (`build/sc_check.csv`). `Mathcad - IEEE Test Feeder Eq. Z for SC Studies.pdf` p. 2 ("IEEE 13 and 123 Node": 115 kV, I3P 13 700 A ∠−80.89°, ILG 10 952.6 A ∠−84.06° → Zpos 0.7673 + j4.7852 Ω, Zzero 0.3474 + j8.518 Ω) |
| 4 | W. H. Kersting and G. Shirek, "Short Circuit Analysis of IEEE Test Feeders", IEEE, 2012 (copyright line "978-1-4673-1935-5/12/$31.00 ©2012 IEEE" on p. 1; file `06281539.pdf` inside package 3) | as 3 | `06281539.pdf` (9 pages) | p. 4: equation (15), Zzero = 0.3474 + j8.5180 Ω, Zpos = 0.7673 + j4.7852 Ω (equivalent system of the 13- and 123-node feeders); "Short Circuit Study Assumptions": balanced 115 kV source, voltage regulators on unity taps, regulator impedance zero, shunt capacitors neglected, load current neglected, fault impedance zero. Used for the 4.16 kV check model (`f7_feeder.build_sc_network`) and as the stated basis of "line regulators: unity tap, zero impedance" in the 11 kV build |

Note on package 3: its `Source.txt` reads "Zpositive = 1.5 + j11.6 ohms, Zzero = 4.8 + j21.1 ohms" without saying
for which feeder or voltage. These values were **not** used. The paper (source 4) and the Mathcad sheet give 0.7673 +
j4.7852 Ω for the 13- and 123-node feeders; with them the model reproduces the published bolted three-phase current at
node 150 (8416.0 A against 8416.8 A in `SCSTDS 123BUS.TXT`) and every other check row within the stated tolerance.

## Sources inherited from the platform (not re-read here; used through unchanged code)

The 11 kV re-basing reuses `src/data_source/stage_b.py` and `src/data_source/faults.py` unchanged, with their own
citations: IS 1180 (Part 1):2014 Tables 1, 3, 4, 6 (DT ratings, 4.5 % impedance, level-1 losses); GETCO/E/TS-XMER/R13
(2017) Data sheet A1 item 12, p. 28 (OLTC −5 % to +15 %, 1.25 % step) and p. 12; CEA Manual on Transmission Planning
Criteria 2025 §5.1.5, PDF p. 35 (66 kV fault level 25.2 kA); NPAG 2011 §9.4 Table 9.1, p. 134 (IEC standard inverse),
§9.16, p. 145 (earth-fault pickup 30–40 %); ABB VD4X manual p. 7 (60 ms breaking); Dagenhart 2000 p. C4-2 (Rf set);
NPAG §11 Eq. 11.4, p. 188 (Warrington arc); Grainger & Stevenson 1994 §11.8, §12.1–12.4 (sequence networks, Dyn
zero sequence). The relay rule is `config/relay.yaml` (Is = 1.2 × year peak, EF = 0.30 × peak, TMS 0.1).

## Values that are our choice (no source)

| Value | Where | Note |
|---|---|---|
| DT load profile map: 123-node DT *i* → 13-node DT *i* mod 13 | `f7_feeder.profile_map` | [our choice]; keeps the v2 measured shapes and unbalance, not swept |
| Relay year peak from the 48 steps with the largest complex-power proxy | `f7_feeder.year_peak_head_current` | approximation of the full-year maximum, stated |
| Starting tap = the 13-node cached tap of the step, then the frozen OLTC controller | `f7_run.simulate` | as E6a's regulated variants |
| Line `max_i_ka` = 1.0 kA | `f7_feeder.LINE_MAX_I_KA` | not used by any result (no ampacity in the 123 data) |
| Event-id offset 7000 | `f7_run.EVENT_ID_OFFSET` | labelling only |
