# E0 v2 candidate audit runner v1

This versioned code package adds `e0-candidate-audit` to the Baldr arena runner. It reads a local E0 v2 ZIP and its hash-pinned evidence overlay, checks schema and sample keys, validates feature presence, and writes a chronological split preview receipt. It does not train or compare models.

The data ZIP and evidence directory are intentionally not included in this code package. Keep them in approved local storage until source reuse and cloud-upload rights are established.

Example from a directory containing the extracted runner, `e0_candidate_v2.zip`, and `first_arena_subsample_20261117_v1/`:

```bash
python run_arena_experiment.py \
  --mode e0-candidate-audit \
  --data-path e0_candidate_v2.zip \
  --evidence-dir first_arena_subsample_20261117_v1 \
  --output-scorecard readonly_audit_receipt.json
```

The receipt's `formal_eligible_rows` remains zero. A mechanical split preview is not a formal comparison or a final holdout.
