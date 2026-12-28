# F7b pre-registration (round 2 of F7: zone margin from the network model)

Machine-readable record: `preregistration.json`. Solution log: `solution_log.md`.

Status: round 2 of F7: an extension designed AFTER the round-1 (f7) sealed results were seen; the round-1 result stays the result of record for f7; round 2 is reported next to it.

## Rule

- **name**: F7b zone rule (src/revision/f7b_zone.py answer_f7b), applied to the first alert of every detected fault of the frozen engine (engine unchanged)
- **model**: positive-sequence Thevenin matrix of the solved network model: r[k][j] = |Z1[j,k]| / |Z1[k,k]|; for every fault bus k the ideal relative-margin interval [lo_k, hi_k) giving zone(k) (f7b_zone.intervals); feeder separation s* = min_k hi_k
- **margin**: candidate n: eps_n = (lo_n + s*) / 2 (eps_n = lo_n if lo_n >= s*)
- **walk**: candidates = buses on the deepest DT's path to the root, deepest first; answer = zone of the first candidate whose set {DT: dip >= D (1 - eps_n)} has its most upstream common node in zone(n); fallback eps_global = middle of [max lo, min hi]
- **parameters**: {'lambda': 0.5, 'cap_x_hi_min': 1.0}
- 123-node: s* 0.02579 (bus 93), eps_global 0.02385; F6 eps 0.00075
- 13-node: s* 0.05525 (bus 675), eps_global 0.03209; F6 eps 0.02762

## Primary criteria (round-1 F7 C1-C5 unchanged, plus N1)

- **basis**: round-1 F7 criteria C1-C5 unchanged (results/revision/f7/preregistration.json criteria; code scripts/revision_f7.py evaluate_criteria, called unchanged), on the NEW 123-node sealed draw (revision.f7b.sealed123, 100 faults + 100 quiet windows, the round-1 sizes): C1 100/100 detected; C2 0/100 quiet windows with an alarm and 0 false-positive alerts; C3 zone accuracy of the F7b rule above the deepest-single-DT baseline on the same detected faults, exact one-sided McNemar p < 0.05; C4 4-class type accuracy >= 81/100; C5 late or untyped first alerts <= 1. C1, C2, C4, C5 are properties of the frozen engine (F7b changes only the zone answer of the same events)
- **N1_no_regression_13node**: 13-node sealed draw (revision.f7b.sealed13, 100 faults + 100 quiet): F7b zone correct count >= frozen engine zone correct count on the same detected faults
- **verdict**: PASS if C1-C5 on the 123-node draw and N1 all pass; otherwise FAIL with the failing criteria

## Sample size

- smallest n of the grid (50, 75, 100, 150, 200, 300) with power >= 0.80 of the exact one-sided McNemar test at alpha 0.05 under the CONSERVATIVE development effect (Wilson 95 % lower bound of the F7b-only rate, upper bound of the baseline-only rate, 123-node development draw), and not below the round-1 n of 100 (so C1-C5 keep their round-1 numbers)
- power at n = 100: development effect 1.000; conservative 0.909

## Sealed sets (generated after this commit)

- **n123**: {'stream': 'revision.f7b.sealed123', 'faults': 100, 'quiet': 100, 'event_id_offset': 12000, 'path': 'f7b_data.draw_123 / build_123 (round-1 f7_run path), frozen engine'}
- **n13**: {'stream': 'revision.f7b.sealed13', 'faults': 100, 'quiet': 100, 'event_id_offset': 14000, 'path': 'f7b_data.draw_13 / build_13 (F1 fresh-draw path, E6a base variant)'}
- **streams_used_before**: revision.f7.faults, revision.f7.zone.bootstrap*, revision.f7.dryrun.* (round 1); revision.f7b.dev, revision.f7b.dev13, revision.f7b.dev.noise.*, revision.f7b.smoke.*, revision.f7b.dryrun.* (this round, development / smoke / pipeline dry run only; the dry run wrote outside the repository and no score of it was used)
- **bootstrap_streams**: revision.f7b.zone.bootstrap.<rule>, revision.f7b.zone.bootstrap.n13.<rule>, revision.f7b.zone.bootstrap.frozen_engine, revision.f7b.zone.bootstrap.n13.frozen_engine, revision.f7b.zone.bootstrap.g11.<rule>, revision.f7b.zone.bootstrap.g11.n13.<rule>, revision.f7b.zone.bootstrap.round1.<rule>

## Comparisons on the same sealed sets

- **frozen_engine**: frozen engine delta 1.75 pp, criteria C1-C5 on the same new draws (the round-1 method of record)
- **f6_eps**: F6 epsilon rule: relative margin kappa x s_min with F6's separation (f1_rules.zone_separations; kappa 0.5), zone answer on the same first alerts (123-node eps 0.00075; 13-node 0.0276)
- **f1_final_rule_set**: full F1 final rule set on the 123-node sealed documents, parameters transferred by the F1 rules (round-1 secondary, descriptive)
- **round1_sealed_rescored**: the round-1 F7 sealed draw (revision.f7.faults; seen) re-scored with F7b: descriptive only, no claim

## G11 sweeps

- **model_line_factor**: the rule's network MODEL with every line length x f, f in [0.25, 0.5, 0.67, 0.8, 0.9, 1.1, 1.25, 1.5, 2.0, 4.0] (data unchanged): F7b zone accuracy and C3 p on the 123-node sealed draw
- **model_line_sigma**: model line lengths x (1 + sigma N(0,1)) per line, sigma in [0.1, 0.2, 0.3, 0.5], seeds [0, 1, 2], streams revision.f7b.g11.lines.<sigma>.<seed>
- **measurement_noise**: E5 noise model (multiplicative Gaussian on every V and I sample) at [0.1, 0.25, 0.5, 1.0, 2.0, 5.0] % on the 123-node sealed records (streams revision.f7b.g11.noise.123.<level>) and [0.5, 2.0] % on the 13-node sealed records (revision.f7b.g11.noise.13.<level>): frozen, F6-eps, F7b, baseline
- **load_x1.3**: 123-node sealed events re-simulated with pre-fault DT load x 1.3 (model at nominal load)
- **breaking_point**: smallest perturbation at which F7b no longer beats the baseline at one-sided p < 0.05 or falls below the frozen engine
