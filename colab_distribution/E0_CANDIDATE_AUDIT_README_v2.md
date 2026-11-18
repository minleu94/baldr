# E0 v2 candidate audit runner v2

This versioned code package adds read-only audit support for the E0 v2 candidate bundle and both the original 1,988-row rights overlay and the supplemental 15-row `6139:2024-01-24` overlay. It validates the base hash, schema, feature presence, sample keys, declared overlay row counts, and a purged chronological split preview. It does not train, compare, or score models.

The data ZIP and evidence directory are not included in this code package. Keep them in approved local storage until source reuse and cloud-upload rights are established.

Example from a directory containing the extracted runner, `arena_first_price_e0_candidate_v2.zip`, and `first_arena_subsample_20261117_v3/`:

```bash
python run_arena_experiment.py \
  --mode e0-candidate-audit \
  --data-path arena_first_price_e0_candidate_v2.zip \
  --evidence-dir first_arena_subsample_20261117_v3 \
  --output-scorecard readonly_audit_receipt.json
```

The current candidate view contains 450,319 research candidates after the 2,003-row overlay and 130 conflict exclusions. Formal eligible rows remain zero. A mechanical split preview is not a formal comparison or a final holdout.
