# F1b references: what was read, and which value or statement was taken

Access date: 2026-12-29. Page numbers are PDF pages of the local copy. No new document was downloaded for this round;
every source is in `docs/References/` and was read for this round at the page given (text layer extracted with
PyMuPDF and checked against the quotation). Round-1 sources (`results/revision/f1/references.md`) are reused where
stated and are not re-listed as new reading.

| # | Source | Where | Statement used | Used for |
|---|---|---|---|---|
| 1 | Alstom Grid, *Network Protection & Automation Guide* (NPAG), 2011 edition. Local: `docs/References/network-protection-and-automation-guide-book(NPAG).pdf` | Ch. 14, §14.1, PDF p. 233 | "80-90% of faults on any overhead line network are transient in nature"; "A small tree branch falling on the line could cause a semi-permanent fault. The cause of the fault would not be removed by the immediate tripping of the circuit, but could be burnt away during a time-delayed trip." | Physical case behind `ARC_SELF` / `SOF_ARC` (a fault whose cause burns away; the arc current ends without the feeder breaker opening) |
| 1 | same | §9.7, PDF p. 137 | "unnecessary blowing and replacing of the fuses present in final circuits of such a system can be avoided if the auto-reclosers are set to operate before the fuse blows. If the fault persists, the auto-recloser locks itself in the closed position after one opening and the fuse blows to isolate the fault." | Physical case behind `FUSE_DT` / `SOF_FUSE` (a downstream fuse, not the feeder breaker, clears the fault) |
| 1 | same | §9.12.3, PDF p. 141 | "the basic approach is to ensure whenever possible that the relay backs up the fuse and not vice versa"; fuse operating time follows an I²t law (§9.12.2, same page) | The fuse acts before the feeder relay: `RELAY_SHARE` cap (t_dev <= 0.9 x relay time) in `src/revision/f1b_sets.py` ([our choice] value of the share) |
| 1 | same | §9.20.1, PDF p. 154 | "with fuse FS2 pre-arcing time of 0.01s (from Figure 9.30)" | A fuse can operate within one 10 ms RMS sample at high current: the G11 duration sweep starts at 10 ms |
| 1 | same | §11, Eq. 11.4, PDF p. 188 | Warrington: R_a = 28 710 L / I^1.4 (R_a in ohm, L arc length in m, I arc current in A) | Arc model of `ARC_SELF` / `SOF_ARC` (as the frozen fault model, `faults.warrington_ohm`), applied at a growing arc length L(t) = L0 + g t |
| 1 | same | §16.3, PDF p. 275 | "The time constant of the transient has a range between 0.1 second (for a 100kVA transformer) to 1.0 second (for a large unit). As the magnetising characteristic is non-linear, the envelope of the transient current is not strictly of exponential form" | R5c: an inrush envelope with tau >= tau_min cannot fall by more than exp(-m x 10 ms / tau_min) over m samples (tau_min = 0.05 s, below this range and below the E1 lower end 0.079 s: [our choice] margin); R5s target tau up to 1.0 s (round-1 weakness (a)) |
| 2 | IS 14697:1999, Table 11, PDF p. 15 (as round 1, row 3) | class 0.5S limit +/-0.5 % | Reference noise sigma_ref = 0.5 % (unchanged from round 1); the 5 % noise runs are ten times this |
| 3 | E5 noise model (`scripts/revision_e5_common.add_noise`): multiplicative i.i.d. Gaussian noise per 10 ms sample | code | R4a's noise model is the same i.i.d. Gaussian assumption; the G11 AR(1) runs break it on purpose |
| 4 | Round-1 sources (`results/revision/f1/references.md` rows 1-7) | as listed there | E1 inrush envelope (25 x I_r at 0.01 s, 8-12 x at 0.1 s), motor start, cold load, capacitor switching, relay settings, E6a variants | Reused unchanged by the generators |

## Values without a source ([our choice], fixed in the pre-registration or swept)

- R4a: the noise estimator (1.4826 x MAD of first differences / sqrt 2), the target alpha of expected noise-only runs
  per burst (chosen on development data from 1e-2, 1e-3, 1e-4), m_max = 8 (the round-1 grid maximum).
- R5c: the ratio r (chosen on development data from 0.3, 0.5, 0.7) and tau_min = 0.05 s.
- R5s: (T, tau) grid; R9: cap_dv_pp grid (development choices; `dev/curves.json`).
- New-case generator: fault duration t_dev log-uniform 0.03-0.30 s, arc elongation rate 2-40 m/s uniform, the fuse
  share 0.9 of the relay time, linear arc elongation from the model's 1 m arc, quasi-static arc solution per 10 ms
  sample, linear superposition of inrush and fault (as round 1). No fuse time-current curve is modelled.
- G11 grids: durations 10-80 ms, white noise 7.5-15 %, AR(1) noise with rho 0.5-0.95.

## Not read

- Any field record of self-extinguishing 11 kV arc currents or of DT HV fuse clearing times; IEEE C37.91, IEEE 242,
  IEEE 399, IEC 60282 (fuse standards), IEC 60034-12, IEEE 1036 (not freely available). The arc elongation model is
  therefore an assumption, swept in G11 only through the duration grid.

## Post-hoc G11 extension (added after the sealed scoring; `scripts/revision_f1b_g11ext.py`)

No new source. The extended grids are [our choice], chosen only to find the breaking points that the pre-registered
grids did not reach: inrush tau 0.02, 0.03, 0.05, 0.07 s (below R5c's tau_min 0.05 s and below the NPAG §16.3 lower
end 0.1 s) and 1.5, 2, 3, 5 s (above the NPAG upper end 1.0 s); SLG fault resistance 50-3200 ohm (above the frozen
model's {0, 5, 20, 50} ohm, `faults.RF_OHM`, Dagenhart as cited in the frozen model).
