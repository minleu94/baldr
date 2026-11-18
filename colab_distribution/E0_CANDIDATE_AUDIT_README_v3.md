# E0 v2 candidate audit runner v3

This versioned code package reads the E0 v2 candidate bundle with the original rights overlay and any additional candidate overlays explicitly declared in the evidence manifest. It validates the base hash, schema, feature presence, sample keys, overlay row counts and candidate-only status, then writes a purged chronological split preview. It does not train, compare, or score models.

The data ZIP and evidence directory are not included in this code package. Keep them in approved local storage until source reuse and cloud-upload rights are established.

Example from a directory containing the extracted runner, `arena_first_price_e0_candidate_v2.zip`, and `first_arena_subsample_20261117_v4/`:

```bash
python run_arena_experiment.py \
  --mode e0-candidate-audit \
  --data-path arena_first_price_e0_candidate_v2.zip \
  --evidence-dir first_arena_subsample_20261117_v4 \
  --output-scorecard readonly_audit_receipt.json
```

The current candidate view contains 450,339 research candidates after 2,023 candidate overlay rows and 130 conflict exclusions. Formal eligible rows remain zero. A mechanical split preview is not a formal comparison or a final holdout.
