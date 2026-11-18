# E0 v2 candidate audit runner v4

This is a code-only package prepared for Colab distribution. Its E0 v2 read-only audit mode also runs with ordinary local Python; it does not call Google Colab or Drive APIs. The local Windows path was exercised against the immutable E0 v2 candidate ZIP and separately stored, hash-pinned evidence directory. Keep both data inputs local while historical source reuse and transfer rights remain unresolved.

Version 4 fixes the chronological split preview so the configured minimum of 1,250 distinct training dates is checked **after** label-end filtering and the 20-session purge. Version 3 could report `mechanical_preview_passed` with only 1,229 surviving training dates; do not use that v3 preview to satisfy the minimum-date condition.

Version 4 validates the E0 v2 schema/hash, feature fields, sample keys, candidate overlays, identity sidecar, and split mechanics. It only reads the candidate data and emits an audit scorecard. It does not train, compare, score, or authorize formal OOS. In the actual local E0 v2 read-only audit, v4 retained 1,250 training dates (183,495 rows) through 2019-05-10, with labels through 2019-06-11; the mechanical 63-date test preview is 2019-06-12..2019-09-09 (9,128 rows). This is an audit preview, **not** a pre-registered untouched final holdout or formal qualification.

The ZIP contains code only. The E0 data ZIP and evidence directory are separate and remain local because the historical source reuse and cloud-transfer rights have not been established.

Local Windows example from the repository root (the runner code is under `colab_distribution`; the E0 ZIP, evidence directory, and scorecard stay in local task storage):

```powershell
.\.venv\Scripts\python.exe .\colab_distribution\run_arena_experiment.py `
  --mode e0-candidate-audit `
  --data-path .\output\tasks\nonml-data-completion-20261114\first_arena_price_e0_20261116_v2\arena_first_price_e0_candidate_v2.zip `
  --evidence-dir .\output\tasks\nonml-data-completion-20261114\first_arena_subsample_20261117_v4 `
  --output-scorecard .\output\tasks\ml-arena-first-price-20261117\runner_v4\e0_v2_candidate_audit_local_v1.json
```

This local audit invocation is not a training/competition command. It only reads the package and candidate sidecars and writes a small JSON scorecard. The existing audited scorecard is `output/tasks/ml-arena-first-price-20261117/formal_subset_v3/e0_runner_v4_readonly_scorecard.json`; its `read_status=passed` confirms the local read/split contract only. It does not resolve source rights, authorize training, or change formal eligible rows from zero.
