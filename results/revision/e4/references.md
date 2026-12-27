# E4 references

No new source was downloaded for E4. One source from the project library was read for this experiment.

| Source | Where | Used for | Read |
|---|---|---|---|
| Z. Zheng, Y. Yang, X. Niu, H.-N. Dai, Y. Zhou, "Wide and Deep Convolutional Neural Networks for Electricity-Theft Detection to Secure Smart Grids", IEEE Transactions on Industrial Informatics, 2018; author manuscript TII-17-2030 | `docs/References/ALL_TII-17-2030.pdf` (project library) | Table I, PDF p. 6: time window 2014/01/01 to 2016/10/31; 42,372 customers; 38,757 normal; 3,615 thieves. §V-A, PDF p. 6: "1,035 days"; the data contain erroneous and missing values. Table III, PDF p. 7: Wide & Deep CNN at training ratio 80 %: AUC 0.7815, MAP@100 0.9503, MAP@200 0.9093. Eq. (14), PDF p. 6: MAP@N (as implemented in `evaluate.map_at_n`). | 2026-12-28, text layer (`pdftotext -layout`) |

Notes
- The CSV in `data/fallback/SGCC_theft_detecton_data/` has 1,034 date columns, one fewer than the paper's 1,035 days
  (`results/revision/e4/data_facts.json` `days`; also `results/layer3/sgcc_full/summary.json` `data.days`).
- The thief count of the file (2,880 + 735 = 3,615, `results/layer3/sgcc_full/summary.json` `split`) equals Table I.
- `docs/References/README.md` asks that verified locations be added to its index. `docs/` is a read-only junction to the
  main checkout in this worktree, so the lines above are recorded here instead; the authors may copy them into the index.
- Group size 448 is not a literature value: it is the v2 mean households per DT [our choice], from
  `results/final/dashboard/theft_inspection.json` `per_dt.*.households_scored`.
