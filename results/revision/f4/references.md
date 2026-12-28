# F4 references

No new source was downloaded for F4. One source from the project library was read for this package.

| Source | Where | Used for | Read |
|---|---|---|---|
| Z. Zheng, Y. Yang, X. Niu, H.-N. Dai, Y. Zhou, "Wide and Deep Convolutional Neural Networks for Electricity-Theft Detection to Secure Smart Grids", IEEE Transactions on Industrial Informatics, 2018; author manuscript TII-17-2030 | `docs/References/ALL_TII-17-2030.pdf` (project library) | §IV-A, Eq. (1), PDF p. 3: missing value x_i (NaN) → (x_{i-1} + x_{i+1}) / 2 when both neighbours are present, otherwise 0; the stated causes of missing or erroneous values ("failure of smart meters, the unreliable transmission of measurement data, the unscheduled system maintenance and storage issues"). Used as imputation I1 (`sgcc.zheng_eq1`). §V-A, PDF p. 6: 42,372 customers, 3,615 thieves, "contains some erroneous data and missing values". | 2026-12-28, text layer (`pdftotext -layout`, pages 3, 4 and 6) |

Notes
- The paper gives no onset date or labelling procedure for the thieves (§V-A, PDF p. 6, "SGCC also explicitly indicated
  that the dataset contains 3,615 electricity thieves"); this is why causes (a) and (d) cannot be checked against a
  known onset and are tested only through their predicted statistical pattern.
- Every other setting of F4 (group size, strata edges, imputation I2, sweep windows) is [our choice] and is listed in
  `design.md` §2.
- `docs/References/` is a read-only junction in this worktree; the location above is recorded here, as in E4.
