# Repository PCE Smoke Acceptance on 2026-12-04

The four post-refactor smokes ran concurrently on Iris. Slurm and the
workflow-specific terminal records confirmed completion for all four. This
acceptance covers execution, evidence handoff, and final export at the recorded
smoke scale. Future launches use the [current HPC checks](../hpc-submit.md)
and the exact source and case selection proposed for that run.

| Workflow | Launch revision | Exercised scope and terminal authority |
| --- | --- | --- |
| Live MultiLang PCE | `cb93f28c12710303140cfe1aa3b6f248b6d2c9e7` | One case with a Plan, Code patch, and official Evaluate receipt. `raw_pce_outcomes.jsonl` and `result.json` record one completed case. |
| Pro v2 standalone PCE | `cb93f28c12710303140cfe1aa3b6f248b6d2c9e7` | One case with a Plan, Code patch, and official Evaluate receipt. `raw_pce_outcomes.jsonl` and `result.json` record one completed case. |
| RPG Autoresearch | `cb93f28c12710303140cfe1aa3b6f248b6d2c9e7` | Seed and one updated guide, each with a train and validation PCE receipt. The verified final guide matches an evaluated snapshot and `private/research_exit.json` records completion. |
| Pro v2 Native GEPA | `98d69b310596348c54d7fcf69f7a58a3cde70f6d` | One iteration with file-backed reflection, a guide proposal, and a final export. Three groups each retained three independent CE receipts linked to the same Plan within the group. `safe_pce_evaluations.jsonl`, `iteration_progress.json`, and `result.json` record those boundaries. |

The [artifact catalog](../../output/catalog.json) records the configuration
paths at those revisions, frozen input locations, terminal Slurm jobs, and
run directories. The current-path launch revision is based on `7d31e2c` from
`main`. The Native GEPA launch revision descends from
`codex/pro-v2-gepa-file-reflection` at `30764e8`. Use that dedicated lineage for
the file-backed Native GEPA method. Keep the exact launch checkout or its
retained source snapshot with the run evidence.

The first attempts exposed a temporary config filename collision during
concurrent submission, a mismatch between the installed transport's checksum
exclusions and rsync filters, and a shared expired or reused Codex login.
The successful retries used fresh run identities with the same frozen inputs.
The launch sources include the temporary-file and auth-classification fixes.
The standalone launches used an equivalent launch-local exclusion list that
passed sync verification.

AR recovered across short Controller slices and finished its final turn after
both evaluations. Its validation preparation reached 17 minutes 34 seconds
in one wave while materializing workspaces on the shared filesystem. The
optional workspace reclaimer skipped the AR root because it lacked a top-level
`run_manifest.json`. The final research receipt and all four PCE observations
were retained.

The original Live 143 v7 deployment keeps its separate source manifest, case
selection, and runtime state. A new cohort launch follows the acceptance checks
for that launch. The smoke results establish workflow behavior at this scale.
