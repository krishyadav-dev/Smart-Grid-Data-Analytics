# F7b references

F7b (round 2 of F7) uses **no new external source**. Nothing was downloaded to `docs/References/revision/f7b/`.

- The 123-node network, its 11 kV re-basing, the relay rule, the DT rule, zone rule Z and the fault generator are
  the round-1 ones, used through unchanged round-1 code (`src/revision/f7_feeder.py`, `f7_run.py`,
  `f7_ieee123_data.py`); their sources are listed in `results/revision/f7/references.md` (IEEE PES DSAS 123-node
  package and Short Circuit Test Case package; Kersting and Shirek 2012; the platform sources inherited through
  `stage_b.py` and `faults.py`).
- The 13-node network and its variants are the platform / E6a ones (`src/data_source/feeder_model.py`,
  `src/revision/e6_perturb.py`), with their own recorded sources.
- The measurement-noise model is the E5 one (multiplicative Gaussian on every V and I sample), reused unchanged.
- The zone margin of F7b is derived from the positive-sequence bus impedance matrix of the solved network model
  (dip change at bus j for a fault at bus k proportional to |Z1[j,k]|, the bus-impedance fault relation already
  used by F6 / F1 `f1_rules.zone_separations`; no new source was read for it in this round). Its two dimensionless choices are **[our choice]**, fixed on development data
  (`solution_log.md` section 4): lambda 0.5 (middle of the ideal margin interval) and the cap of the competitor side
  at the feeder's smallest separation s*.
- The sample-size rule (exact one-sided McNemar power, Wilson 95 % bounds) uses textbook formulas implemented in
  `src/revision/f7b_zone.py` (`power_mcnemar`, `mcnemar_one_sided`) and `src/analytics/evaluate.py` (`wilson`).
