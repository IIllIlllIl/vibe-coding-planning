# Archived Analysis Entry Points

The two checker PPT generators bind a June 2026 result cohort and presentation.
They are historical reproduction code, not a maintained presentation framework.
Their imports and source paths refer to that original repository revision.

`test_checker_rule_style_probe.py` verifies the retired Checker-only probe's
exact inputs and repetition counts. Run that historical test from checkpoint
`50c54ab`. The shared paired-Slurm wrapper still resolves the probe module
through `scripts/tools/run_checker_rule_style_probe.py`.
