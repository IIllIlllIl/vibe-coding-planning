# Output Workspace

The [artifact catalog](catalog.json) locates result authorities.
[Formal run history](../docs/history/README.md) records which versions and
inputs produced them. Use Slurm, run manifests and checkpoint state to check
live or interrupted work.

- Active repository PCE writes under its bound run directory. A submitted
  experiment keeps its original source, frozen data and execution identity.
- Preserve raw trajectories, Plan/Code checkpoints, evaluator receipts and
  run status records. Move whole run directories only after the owner is
  inactive and the new path and provenance are verified.
- Historical official scores, incomplete attempts, and diagnostic
  observations retain their original definitions and attribution.
- Keep private artifact markers with operational evidence when copying or
  archiving it. Publish only reviewed summaries and catalogs. See
  [result retention](../docs/knowledge/hpc-result-retention.md).

The separate [output archive](archive/README.md) holds superseded, smoke, and
invalid artifacts with their lifecycle records.
