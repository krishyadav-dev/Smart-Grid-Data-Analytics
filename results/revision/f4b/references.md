# F4b references

| Source | Where | Used for | Read |
|---|---|---|---|
| Z. Zheng, Y. Yang, X. Niu, H.-N. Dai, Y. Zhou, "Wide and Deep Convolutional Neural Networks for Electricity-Theft Detection to Secure Smart Grids", IEEE Transactions on Industrial Informatics, 2018; author manuscript TII-17-2030 | `docs/References/ALL_TII-17-2030.pdf` (project library) | §V-A item 3, Eqs. (13)-(14), PDF p. 6: P@k = Y_k / k (Y_k = thieves among the top k) and MAP@N, computed on the test list sorted by score, top N. Used to define the secondary criterion (P@k at k = 1 % of the rows). §V-A items 1-2, PDF p. 6: 42,372 customers, 1,035 days, 3,615 thieves "explicitly indicated" by SGCC. | 2026-12-29, text layer (`pdftotext -layout`) |
| SGCC dataset release, GitHub repository henryRDlab/ElectricityTheftDetection, https://github.com/henryRDlab/ElectricityTheftDetection | online, accessed 2026-12-29 | README: the release is `data.zip` with parts `data.z01`, `data.z02`, "42,372 electricity customers within 1,035 days" (2014-01-01 to 2016-10-31). No additional labelled customers or second release are mentioned. Used only for the data check (C-1). Nothing was downloaded. | 2026-12-29 (web page) |

Notes
- Every F4b setting not named above (zero rule, H share, sweep grids) is [our choice] and listed in `design.md`.
- The physical reason for the zero rule (a 0-kWh day gives a log ratio set by ε and the peer mean) follows from the
  frozen formula `ntl_step.peer_log_ratio` (y = log((E + ε)/(P + ε)), ε = 0.1 kWh, `src/analytics/ntl_step.py`), not
  from an external source.
