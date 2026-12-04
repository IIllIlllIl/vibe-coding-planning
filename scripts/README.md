# Script Entry Points

Use the shared entry for the current operation and express run-specific
differences in the reviewed configuration. [HPC operations](../docs/hpc-submit.md)

| Operation | Maintained entry |
| --- | --- |
| Submit one repository Safe PCE controller slice | [hpc_submit_swe_verified_pce.sh](hpc_submit_swe_verified_pce.sh) → [run_swe_verified_pce_hpc.py](run_swe_verified_pce_hpc.py) |
| Submit an opt-in Autoresearch or GEPA controller slice | [hpc_submit_batch.sh](hpc_submit_batch.sh), using `--autoresearch-config` or `--gepa-rules --gepa-config` on the selected source revision |
| Run or inspect the persistent Supervisor | [hpc_supervisor_service.py](hpc_supervisor_service.py), using [hpc_resume_loop.py](hpc_resume_loop.py) and [hpc_runtime.py](hpc_runtime.py) |
| Inspect a run without submitting work | [hpc_run_status.py](hpc_run_status.py) |
| Prepare repository history or run no-model Base/Gold | [tools/prepare_swe_rpg_runtime.py](tools/prepare_swe_rpg_runtime.py), selecting history or calibration |
| Verify the Native Codex startup boundary | [tools/verify_codex_sif_startup.py](tools/verify_codex_sif_startup.py) |
| Repair SIF read permissions and verify the round trip | [tools/repair_sif_permissions.py](tools/repair_sif_permissions.py) and [tools/verify_sif_permission_roundtrip.py](tools/verify_sif_permission_roundtrip.py) |
| Inspect private-artifact and credential risks before a commit | [tools/check_commit_safety.py](tools/check_commit_safety.py) |
| Review credential exposure in one explicit private run directory | [tools/review_credential_exposure.py](tools/review_credential_exposure.py) |
| Reversibly consolidate old result files | [tools/consolidate_cold_results.py](tools/consolidate_cold_results.py) after reviewing the selection |

The shared repository-PCE wrapper selects the dataset from `mode` in `--config`.
`VIBE_PCE_CONFIG_MODE` is an optional assertion for callers that supply it.
Use the shared Supervisor for reviewed new identities. The deployed Live v7
transport belongs to that run's provenance. The
[post-refactor acceptance record](../docs/history/repository-pce-smoke-acceptance-20261204.md)
identifies the exact source used by each smoke.

The current windowed SIF preheat implementation is
[hpc_submit_swe_bench_pro_preheat_smoke.sh](hpc_submit_swe_bench_pro_preheat_smoke.sh).
Use the windowed arguments and reviewed request manifest for that operation.
Launch-specific evidence stays with the dataset preparation record.

[Formal history](../docs/history/README.md) identifies optional optimizers,
standalone legacy workflows and the source of the documented run. Use the
original source checkout to reproduce an archived script's recorded paths.
[Superseded scripts](archive/legacy_entrypoints/README.md) stay in the archive.
