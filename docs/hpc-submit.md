# ULHPC Operations

> Authority: acceptance, submission, recovery, credentials, and storage for
> the maintained HPC execution path.

## Scope

Repository Safe PCE runs a Planner, fresh Coder, and fresh evaluator in
sequence for each case. An explicitly configured preparation wave uses
separate no-model elements. Use the [maintained script index](../scripts/README.md)
to submit and inspect current work. The [formal run index](history/README.md)
locates the evidence for other methods and historical executions.

## Acceptance before expanding a run

1. Identify the closest completed baseline. Review the candidate source
   changes, frozen inputs and measured resource usage against its receipts.
2. Verify SIF and base identity, complete normal-user workspace materialization,
   and import representative history bundles into worker workspaces. Preserve the
   source image's shallow history boundary when present.
3. Exercise the existing Native startup probe for the actual role and image,
   including interpreter selection, tool isolation and policy hooks. Calibrate
   official scoring in separate fresh Base and Gold workspaces.
4. With explicit model-job authorization, run a small representative set
   through the real worker and the exact staged source used for the proposed
   run. Check the original Plan, its handoff to Code and official evaluator
   receipts before releasing the full wave. Base/Gold and history preparation
   do not exercise agent startup.

Read [engineering contracts](engineering-contracts.md#repository-pce-dataset-bindings)
for workspace, evidence and resource requirements. The
[post-refactor acceptance record](history/repository-pce-smoke-acceptance-20261204.md)
identifies the observed coverage and exact source revisions for the four smokes.

## Credentials And Connectivity

Use project wrappers rather than constructing remote scripts containing
credentials. Secrets are sourced only on Iris from private files. SWE-chat
acquisition uses:

```bash
set +x
source ~/.config/vibe-coding-planning/huggingface.env
test -n "${HF_TOKEN:-}" || exit 2
```

The token must not enter configs, SSH arguments, stdin payloads, logs,
manifests, generated job files, or Git history. Keep the remote directory mode
at `700` and the env file mode at `600`.

Existing private local/HPC auth files are required provider state, not result
logs. Retain them outside experiment inputs and Git. Results stay in the
standard ignored roots and are reviewed after execution without automatic
text substitution; see the [private-results and review contract](engineering-contracts.md#private-results-and-post-run-credential-review).
That review is independent of Slurm/learning and cannot block a run based on a
credential-shaped keyword. Known auth failures and source-policy integrity
errors retain their established operational failure handling.

For shared repository PCE, pass one reviewed configuration. Its `mode` selects
the dataset and the Planner and Coder select their credential requirements.
Native-only PCE uses the configured Codex authentication files. A PCE with an
API-key role sources the private provider environment on HPC.

An authentication error can surface during Native CLI configuration loading,
including while the startup check parses the source-policy hooks. Review the
retained preflight diagnosis. For an expired or reused refresh token, renew the
private Iris login before continuing. Follow the existing recovery rules for
the affected run and retain its original failure receipts.

Sandbox DNS, timeout, or SSH failures are not evidence of a real ULHPC problem.
Repeat an important read-only check with approved network access before
diagnosing Iris, VPN, SSH, or credentials.

## Recovery, not submission-count limits

The maintained experiment Supervisor has no `--max-runs` or
`--recover-controller-error-type-once` option. Ordinary Controller/staging
failures retry after active-job and identity checks. Confirmed external
exhaustion/cancellation and exhausted Worker task budgets stop automatic recovery;
source/config identity changes still prohibit silently submitting a different experiment.
`hpc.max_task_attempts` includes the initial execution and persists across
Controller resumes. Repository PCE/preparation currently allows three attempts;
existing lower learning-role budgets remain unchanged. Waiting/yield/resume is
not another Worker attempt. An exhausted batch cannot automatically reopen.
Unavailable status waits rather than authorizing a duplicate. Required state
save failures retry the same payload, keeping an acknowledged job ID in memory.
See the [current acceptance contract](knowledge/blocking-policy-acceptance-20261028.md).
Archived launch files retain historical arguments for provenance and must be
adapted before use with the current entry point.

For GEPA, reaching the iteration target is not proof that final result export
completed. After the engine records `optimization_completed`, the Supervisor
retains recovery until the result authority exists. User-selected early stops
remain effective while optimization is still in progress.
For a search whose final checkpoint already records `optimization_completed`,
`hpc_submit_batch.sh --gepa-rules --gepa-config PATH --finalize-only` reuses the
same staging/submission path but invokes only the existing report exporter.
It requires matching non-source experiment semantics and aligned final state,
loads the checkpoint once, and starts no search, Agent or evaluator. It does
not source provider credentials. Reporting-source changes are permitted only
on this postprocessing path; normal resume identity checks are unchanged.
The prompt bundle may move with a separate reporting staging root only when
its frozen content hash matches; a changed prompt digest remains incompatible.

AR uses the same local Supervisor and `hpc_submit_batch.sh
--autoresearch-config PATH`. `max_experiments` (including seed) limits PCE
evaluations; completion additionally requires the Agent's final turn saved in
`private/research_exit.json`. After all scores are saved, short owner slices
may resume that same session to finish its log and chosen guide without any
further PCE evaluation. Do not set a GEPA iteration target for AR. Short owner slices
resume the explicit Native session and the pending frozen PCE evaluation;
active nested PCE arrays are checked through the shared state enumerator before
resubmission. Preserve the original source identity for a reviewed runtime
upgrade; `--check-resume` performs its compatibility check without model calls.
See [the AR lifecycle contract](history/codex-pce-research.md#evidence-and-stopping-boundaries).

## Retained Slurm Resource Contract

When an explicitly approved Offline or PolyBench operation is needed, start
with the measured project defaults:

| Role | Initial resources |
|---|---|
| Controller | 1 CPU / 4G |
| Offline Checker or Reflection task | 1 CPU / 4G |
| PolyBench PCE/PCCE task | 1 CPU / 4G |
| SIF preheat | 1 CPU / 4G |
| Offline GEPA main run | `search.parallel=2`, 2 CPU / 8G |

Do not use 8 CPU / 32G as a default. More than roughly `4G × CPUs` on the
`batch` partition needs measurement-based justification. Do not run concurrent
writers against a shared SIF cache.

After a long Slurm job completes or fails, inspect:

```bash
sacct -j <jobid> \
  --format=JobID,JobName,State,Elapsed,AllocCPUS,TotalCPU,ReqMem,MaxRSS
```

Use `TotalCPU / (Elapsed × AllocCPUS)` and `MaxRSS / ReqMem` to justify the next
resource request. Preserve the existing rule that one Slurm array element owns
exactly one Agent or benchmark task; array concurrency is a scheduler limit,
not worker-internal parallelism.

## Memory Accounting

Memory-per-core policy and terminal-run measurements are recorded in
[`knowledge/hpc-memory-accounting-20261013.md`](knowledge/hpc-memory-accounting-20261013.md).
Separate lightweight learning roles from repository/search and benchmark-test
tails. Remote LLM inference does not load model weights on compute nodes;
Controller JSON aggregation, Git operations and test subprocesses can dominate
local memory. An OOM-capped MaxRSS is not proof that the workload fits that limit.
Recheck partition defaults and actual AllocTRES; switching to bigmem while
retaining an explicit 4G request does not request its larger default allocation.
No partition or memory increase is authorized by these measurements alone.

For Native jobs with Agent networking disabled, retain CLI provider networking
and disable only the tool permission profile. Use the same generated policy
for startup checks and inference; `verify_codex_sif_startup.py` accepts
`--tool-network-disabled` with the existing preflight modes. The production
runtime checks actual socket permission denial before model use. Do not use
a whole-container `--network none` flag for the Native CLI or modify Host
firewall/DNS state to implement this policy.
The shared Native command also disables Apps/connectors and built-in web
search: service-side tools bypass the command network sandbox. A successful
socket probe alone is insufficient source-isolation acceptance; inspect the
actual tool inventory and events in the authorized compute-node smoke.

## Submission and storage

Use the [shared repository-PCE wrapper](../scripts/hpc_submit_swe_verified_pce.sh),
the [Supervisor](../scripts/hpc_supervisor_service.py) and the
[read-only status entry](../scripts/hpc_run_status.py). Use a clean checkout and
the reviewed dataset/worker configuration. For the opt-in AR and GEPA paths,
use the [batch wrapper](../scripts/hpc_submit_batch.sh) from the selected source
revision with the corresponding runtime YAML.

Start the Supervisor with the reviewed launch YAML after HPC authorization.
Inspect standalone PCE with its runtime YAML and the canonical remote run root.
Use the method-specific terminal records above for AR and GEPA.

```bash
conda run --no-capture-output -n mini-swe python scripts/hpc_supervisor_service.py start --launch-config PATH_TO_SUPERVISOR_YAML
conda run -n mini-swe python scripts/hpc_run_status.py --config PATH_TO_RUNTIME_YAML \
  --remote-run-root /scratch/users/IRIS_USER/vibe-coding-planning/run_state
```

Independent approved runs can overlap under Slurm. Give each run a distinct
Supervisor session, job name, and run directory so its staged source and
writable state remain isolated. Preserve the approved worker concurrency and
reuse the immutable SIF and input caches. The standalone wrapper serializes
the local `ulhpc-submit` handoff within a checkout.

When `ulhpc-submit` reports a file-count mismatch for excluded paths, compare
its manifest exclusions with the rsync filters. Use an equivalent basename
pattern for a uniquely named excluded file if the installed manifest checker
matches basenames. Apply this to the launch-local connection configuration and
retain the integrity check.

- Shared path and conservative submission-copy lifecycle:
  `scripts/hpc_runtime.py`. New supervisors opt in with `--reclaim-staging`
  and derive an experiment-specific staging directory from `job_name`.
  Run roots with a verified top-level `run_manifest.json` may additionally
  use `--reclaim-workspaces`. After all Controllers and workers stop, it
  removes exact per-attempt `workspaces` directories and retains checkpoints,
  trajectories, outputs, failures, Slurm logs, SIFs, and shared history bundles.
  For AR roots whose terminal record is `private/research_exit.json`, use the
  [reviewed retention workflow](knowledge/hpc-result-retention.md) for run
  artifacts and the Supervisor's staging cleanup for submission copies.
  With separate repository-PCE preparation, complete `prepared_repository`
  handoffs survive routine idle cleanup until consumed. Terminal cleanup may
  additionally reclaim them through `include_prepared=True`, only after all
  jobs stop. The preparation array is a visible top-level `pce_prepare` phase;
  it runs no model and does not source the private provider env file. Capacity
  checks must account for up to three prepared trees per ready PCE case.
- Repeated executions of one frozen PCE selection remain one workflow: use one
  Supervisor and one Controller. Scientific repetition is a task-manifest
  field, not a reason to create more supervisors or run roots. Normally one
  phase is one Slurm array; an explicitly approved PCE storage window may use
  sequential bounded arrays within the same logical batch.

Supervisor and read-only status use the shared fixed-depth batch/window state
enumerator in `hpc_runtime.py`; do not recursively glob `hpc_tasks`, which also
contains disposable repositories and virtual environments. Both use the
existing cluster-specific modern login interpreter, not bare Iris `python3`.
Status unavailability retains the existing wait/no-duplicate-submission policy.

Completed configs and evidence are not launch defaults. Any new experiment
requires frozen inputs, a distinct run identity and directory, budget, stopping
condition, acceptance criteria, and explicit approval.

New result authorities use
`/scratch/users/$USER/vibe-coding-planning/run_state`; do not introduce new
home-based result roots. A workflow-specific submit wrapper may remain while
its Agent environment differs, but it must delegate polling, resume, and
submission-copy lifecycle to the shared supervisor/runtime layer.

New supervisor launch YAMLs omit remote storage arguments. The shared
supervisor derives an experiment-specific staging root from `job_name` and uses
the canonical dataset and run-state roots from `scripts/hpc_runtime.py`. An
explicit path remains supported only for audited historical reproduction or a
documented storage exception.

If a runtime config binds an `inputs.selection` file outside its staged
`paths.dataset_snapshot`, the shared batch wrapper stages and links the
selection's containing frozen directory separately. This is required because
the fixed-worktree sync excludes the complete frozen dataset family to avoid
colliding with dataset symlinks. Config, dataset, and selection fingerprints
are still validated by the Controller before any Agent task is submitted.

## Pro v2 selected runtime preparation

An accepted SIF cache provides image bytes for the frozen inventory. Before
the selected-case smoke or learning launch, use the existing Pro SIF auditor
with explicit requests to check the base commit and repository directory.
Bind its results to the preheat hashes and retain OCI acquisition evidence.
Freeze the selected official Harbor assets with `--dataset-version v2` in
`scripts.tools.freeze_swe_bench_pro_pce_inputs`.

Use the shared `scripts.tools.prepare_swe_rpg_runtime` coordinator with a
`swe_bench_pro_v2_pce` source config and an independent operation directory.
Its compute array materializes and validates the ancestor-only Git history
and calibrates the fresh official verifier with Base and Gold. It uses no model
credentials. Review the per-case receipts, successful Base/Gold separation,
and Slurm accounting before launching Agent waves.

For a history-only recovery blocked by an unreadable non-Git image path, set
`execution.history_copy_git_metadata_only: true` and use `--checks history`
with a separate operation config. The preheater checks the same SIF and base
identity and uses the existing ancestor-only bundle validator. Full repository
materialization for PCE and Base/Gold continues to use its standard path.

No-model calibration can set `execution.calibration_use_node_tmp: true` to
place its disposable repository worktrees in compute-node `/tmp`. Base and
Gold still use separate fresh worktrees, and verifier evidence stays in the
operation directory on scratch.
For isolated Pro v2 calibration of an image with root-owned worktree data,
`execution.calibration_copy_image_with_fakeroot: true` uses Apptainer's user
namespace for the source archive read. The verifier runs with the normal UID.

For Pro v2 PCE, `execution.node_local_workspaces: true` requires
`execution.workspace_preparation: inline`. One worker prepares and cleans a
fresh checkout per phase under its compute-node `/tmp`. Attempt evidence and
checkpoints stay in the run directory on scratch.

The small GEPA acceptance run uses the existing Supervisor, shared Safe PCE
workers, immutable input package, and a clean source checkout. Keep PCCE test
IDs and task assets out of the learning package. Audit the recorded Plan
checkpoint, its three independent Code/Evaluate observations, official reward
receipts and terminal export. The strict improvement gate governs candidate
validation as in the completed RPG baseline.

## Aion Compatibility

The Safe PCE shared scratch layout and frozen SIF cache are visible from Aion.
Use an Aion-specific local `ulhpc-submit` config with host
`access-aion.uni.lu`; do not change a host-wide network or module setting.
`ulhpc-submit --no-conda` correctly loads Aion's `lang/Python/3.11` and
`tools/Apptainer` modules on compute nodes. The bare login-node `python3` is
not the experiment interpreter.

A 1 CPU / 4G request was accounted by Aion as three allocated CPUs because of
the cluster's memory-per-core policy. Current requests are 1 CPU / 1750M on
Aion and 1 CPU / 4G on Iris, as specified in `engineering-contracts.md`.
After an Aion OOM, explicitly migrate to Iris rather than silently increasing
Aion memory and therefore its allocated CPU count.

Aion scratch has a per-user file-count quota independent of free bytes. A run
that expands many SIF repositories concurrently can exhaust that quota even
when `df` reports ample capacity. Before a large Safe PCE launch, inspect the
user file quota as well as bytes. Phase workspaces are disposable; enable
`--reclaim-workspaces` for resumable runs, but do not treat cleanup as a
substitute for controlling the peak number of simultaneously materialized
repositories.

When measured inode usage requires a peak bound, set
`hpc.max_running_array_tasks`. The Controller still submits every unfinished
task in one Slurm array; Slurm's `%N` suffix limits only how many array elements
may run simultaneously. This is an operational storage throttle, not an
experimental split or worker-internal parallelism.

With separate PCE preparation, a `%N` throttle alone does not bound all retained
ready trees: they remain on scratch after their preparation jobs stop. Use the
explicit `execution.pce_window_size` case window when approved; `8` means at
most eight physical PCE units / 24 prepared phase trees, including validation
waves. It does not change GEPA sampling or its all-results learning barrier.
Retain byte/inode capacity acceptance for the actual window, not just its case
count. The [RPG storage audit](knowledge/rpg-workspace-window-storage-audit-20261029.md)
records measured footprints and the limits of that acceptance.

Safe PCE must not run whole-repository aggressive Git garbage collection in
each Agent phase. Agent-visible history is prepared once as a cache artifact
keyed by the frozen SIF SHA-256 and dataset base commit. The artifact contains
only the base commit and its ancestor closure; Plan and Code receive separate
SIF-derived worktrees whose Git metadata is replaced from that verified
artifact. The evaluator continues to use the original immutable SIF.
