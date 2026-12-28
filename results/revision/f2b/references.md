# F2b references

F2b (round 2 of F2) adds no new external source. Every sourced value it uses is a round-1 value, cited in
`results/revision/f2/references.md` (BSES Delhi AMISP SLA data-availability levels; IS 2705 (Part 2):1992 Table 1C,
CT class 0.5S; IS 14697:1999 Table 11 via E5), and the round-1 criteria are copied unchanged from
`results/revision/f2/preregistration.json` `criteria`.

The F2b layer (`src/revision/f2b_shrink.py`) weights each DT-day estimate against its local trend by the ratio of two
variances (tau2 / (tau2 + V)). This is ordinary inverse-variance weighting; no paper is cited for it, and its two
parameters are **[our choice]**, fixed on development draws and swept in G11:

| Parameter | Value | Status | Evidence |
|---|---|---|---|
| `half_window` (local trend, ± days) | 14 | [our choice] | `results/revision/f2b/dev/candidates.json` `aggregate_shrink_grid`; G11 `g11b_primary_band.param_sweeps.sweeps.half_window` |
| `tau2` (kWh², variance of the true DT-day theft around its local trend) | 25 | [our choice] | as above, `…sweeps.tau2` |
| `ratio_half_window` (noise model, ± days) | 14 | [our choice] | not tuned; the round-1 imputer uses month and day type |
| `v_scale` (factor on the label-free noise variance V) | 1 | [our choice] | G11 `…sweeps.v_scale` |

No field source was found for the day-to-day spread of a household's consumption when its meter is offline, for the
day-to-day spread of DT-level theft, or for one-day theft bursts; these are measured on the simulated year
(development draws only) or swept as assumptions.

Injection 5 (the sealed base): `scripts/revision_f3_engines.py` (F3), `results/layer3_v2/ntl_inj5/sealed.json`; theft
families N1–N6: `src/data_source/theft_families_f3.py` and `results/revision/f3/references.md`.
