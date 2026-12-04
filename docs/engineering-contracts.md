# Shared execution contracts

Authority: reusable engineering requirements for ACE and Safe PCE. Research
design, experiment outcomes, and changing run progress belong in other documents.

## Research-prototype acceptance boundary

### Necessary-flow whitelist

Classify a component by its **downstream experiment consumer**, not its filename
or whether it is called a log. Keep one implementation of each responsibility:

| Necessary responsibility | Main-flow consumer / retained authority |
|---|---|
| Frozen task/split, prompt/model/config identity, SIF/base/ancestor history and visibility | Worker setup and isolated Agent/evaluator execution |
| Task + rules -> original Plan; task + exact Plan -> original implementation patch | Coder, official evaluator and subsequent learning |
| Complete Agent investigations and official test evidence/outcome | Reflector inputs; a scalar score cannot replace these bodies |
| Complete physical observations, unchanged repetitions and scores | GEPA comparison, validation, seed replay; `safe_pce_evaluations.jsonl` is a **main-flow record** |
| Required views and optional raw evidence archive, deterministic reference mapping | Actual Agent inputs and decoding; optional *reading* is not optional *preservation* |
| Complete Ref wave -> Cur -> conditional Refiner -> validated candidate and training-only counters/history | Existing ACE transaction and GEPA candidate evaluation |
| Atomic outputs, task/submission state, phase checkpoints, GEPA state and its RNG/sampler companion | Existing retry, reconciliation, yield/resume and duplicate-launch prevention |
| Prepared workspace identity and bounded live-workspace admission | Correct phase isolation and continued capacity for later tasks |

Everything outside this whitelist must identify a real main-flow consumer
before becoming a prerequisite. Otherwise it is a best-effort diagnostic,
offline export, or unused code to remove—not a new acceptance gate.
The opt-in Native subagent learning coordinator is one explicitly declared
Agent unit: its subthreads share the SIF and its two turns preserve the existing
Host Ref-validation/counter/Cur boundary. It does not change generic Slurm
submission, retry or checkpoint ownership. Evidence-reading priority is an
experimental adapter choice, not a Supervisor policy; see the
[coordinator contract](history/safe-pce-ace-gepa.md#native-subagent-coordinator).
The opt-in [whole-candidate reflection](history/safe-pce-ace-gepa.md#whole-candidate-codex-reflection)
arm replaces ACE's internal learning transaction with one Agent-authored full
candidate. It reuses that same phase executor, Native boundary and lossless
evidence writer; absence of ACE reports/counters is a declared method change,
not permission to replace PCE, GEPA selection or generic recovery components.
Do not introduce a second workflow/receipt framework to enforce this list.
Host validation feedback is the next Agent's input. Live Slurm observations
and durable task state drive recovery; the separate `slurm_status.json` copy is
best effort, written once without retries. Retained legacy consumers can use
that copy when available but must not fabricate an outcome when it is absent.
A second copy of that failure, a rendered tree, or a source-access summary is
not needed to deliver a valid result.

Preserve the smallest authoritative path from original Agent outputs to official
evaluation and learning. Reject missing, misbound or contaminated scientific
inputs; do not repair them, impute outcomes, or commit partial learning history.
Do not promote duplicate diagnostics, telemetry or cleanup into scientific
acceptance conditions. A low-level helper exception alone does not establish
that the workflow stops: follow its caller and test the actual Worker path.

Supervisor staging/workspace cleanup is best effort after the established
active-job checks. Record errors without changing a completed run or preventing
an otherwise valid resume. Required result/checkpoint writes retry the same
serialized payload before propagating an error; do not invoke an Agent to retry
an already-produced output's save.
Atomic saving is a storage primitive, not a new Slurm phase: serialize each
payload once, write a sibling temporary file and replace the destination only
on success. JSON checkpoints and the single-writer Safe PCE replay JSONL reuse
the same atomic replacement/retry implementation. Replay scans retain canonical
row hashes rather than full serialized history; stream-copy its original bytes
before appending new observations. Seed replay retains only matching seed
validation outputs; reporting retains scalar validation metrics, not training
trajectories. A failed write leaves the previous replay input intact. Omit only
exact cached-row repeats; never collapse distinct task executions or repair
an existing malformed scientific record. Whole-file Unicode reads and repeated
history concatenation can exceed Controller RAM well before byte quotas fill.
`JsonlLogger.write_optional` and `optional_diagnostic` in the existing audit
module are for **all non-consuming diagnostics**, not just billing/cleanup.
Their construction/writes/computation cannot mask success, original failure or
`ControllerYield`. Never wrap required Agent completions, Plans, patches,
scores, history, source decisions or checkpoints in these helpers.
GEPA catches ordinary callback exceptions: companion checkpoint failures must
reach the established `OfflineReflectionBlocked` boundary, not be swallowed
as a warning while later iterations advance.
Keep auxiliary publication metadata outside Agent inputs. Current exceptions
and the evidence-transform inventory are recorded in the
[blocking-policy/module audit](knowledge/blocking-policy-acceptance-20261028.md).

Use bounded recovery before stopping on unusable output. Return concrete format
errors to the Agent, retain the rejected original, and retry only the affected
task through the existing attempt mechanism. Missing Stop delivery or diagnostic
receipts alone cannot invalidate a Plan/patch that passes the independent role
checks. Keep Stop's same-session correction and the original Plan, patch-file
and staged-diff-hash validation; never turn retry into Host repair.
Diff verification occurs after Code submission, not during pre-Slurm environment
preparation. An unavailable Git/hash command is an operational failure, not
proof of an invalid Agent patch. Only a completed comparison can attribute a
mismatch to the Agent. Native Stop defers an unavailable check to independent
post-turn validation rather than asking the model to rewrite its submission.

Classify errors only as far as needed to choose recovery. Reject incompatible
inputs without using or repairing them. Regenerate an unusable Worker output
through its existing task attempt, retaining the original and feedback.
A generic exception name or `block_run` flag is not evidence that recovery
cannot continue. Confirmed provider authentication/credit exhaustion, ENOSPC /
EDQUOT, explicit cancellation and durable task-budget exhaustion stop automatic
retries. Frozen launch identity changes still prevent submitting a different
experiment under the same run.

The current repository Safe PCE path reuses Online's `scored_agent_failure`:
after three recorded failures in the same Planner/Coder phase, produce a
distinct `pce_status=agent_failed` outcome with score 0, last raw failure and
all available successful checkpoints. Evaluator is explicitly `not_run`;
never invent an empty successful Plan or patch. Environment/setup/parser/storage
failures are not Agent failures and remain unscored while recovering and after
exhaustion. Infrastructure attempts do not count toward the three evidenced
Agent failures required to assign an Agent-failure zero.
Unknown evaluator checkpoints are not reused as completed evaluations.
PolyBench uses the same shared checkpoint predicate. A newly unknown evaluator
result enters its existing evaluator retry rather than a completed checkpoint;
resuming an older unknown checkpoint retries only evaluation. Save the original
Code patch/trajectory before optional workspace inventories or duplicate exports.
Only the first unfinished phase retries; successful Agent outputs remain intact.
An explicitly rejected Code application is unfinished Code, not an invitation
to replay the same evaluator input. RPG routes setup=0/test_patch=0/code_patch=1
to Coder; Verified requires recorded patch-rejection return codes. Missing
commands, official-test-patch/setup/parser errors stay with evaluator recovery.
Before retry, preserve the rejected Code payload and evaluation evidence in one
`code_rejections.json` next to its checkpoint. A shared checkpoint predicate
prevents execution, preparation or terminal finalization from reusing that
rejected checkpoint; the original Plan remains reusable. The replacement Code
gets a fresh workspace, its own previous patches and generic application-failure
feedback, never hidden official-test contents or paths. This uses the existing
Worker/task attempt, not an extra Coder loop. Three evidenced Code submission
failures use the existing Agent-failure zero, explicitly distinct from official U.
RPG rejection evidence includes the original available stage logs in the existing
learning archive. Unreadable failure logs are identified explicitly without
replacing the original failure or adding a diagnostic retry. They remain absent
from the Coder feedback. Current PCE does not write an evaluator-start marker;
legacy PCCE owns that callback for its retained timeout-reporting consumer.
`hpc.max_task_attempts` is an absolute task budget including the initial
execution, not a per-recovery-wave allowance. Repository PCE/preparation uses
three attempts; existing lower learning-role budgets remain unchanged.
Normal Controller wait/yield/resume does not consume or reset that budget.
An exhausted task batch stays exhausted across resume and carries its structured
failure through the learning adapter and Controller to Supervisor. No automatic
fourth PCE attempt or substitute Ref/candidate is allowed. PCE retains completed
siblings and continues unaffected later windows; incomplete evaluation withholds
the fixed batch's learning scores. Preparation exhaustion preserves successful
preparations and stops before dependent PCE submission, without synthesizing
an Agent failure. Restarting after a repair needs explicit authorization and
the usual frozen-identity checks.
Fixed comparison membership and atomic training history remain unchanged.

Keep diagnostic file counts bounded: one append-only event stream per
run/attempt, one combined Slurm stdout/stderr file per array element, and
bounded optional source/trace indexes. Worker failure envelopes retain original
errors and trajectories; do not also write per-role and per-attempt copies of
the same failure. Canonical learning outputs live in Worker outputs, with raw
Agent completions retained separately; no second resolved-completion file is
needed. Preparation baseline evidence stays at its original preparation path,
not a copied tree after handoff. These rules do not authorize deletion or
rewriting of historical scientific artifacts.
For current repository PCE, the Code checkpoint already retains the exact patch
and trajectory; do not require an extra raw-patch sidecar before that checkpoint.
For `split_code_test_v1`, it also retains the exact test patch. Skip legacy
post-submission Git recapture and duplicate workspace-evidence/unstaged-patch
files. Historical single-patch execution still needs that diagnostic capture;
preserve its compatibility rather than deleting historical test evidence.
Native PCE returns its complete trajectory to the same checkpoint/failure
envelope without another standalone trajectory copy. Successful learning
batches need only their required replay records; the optional physical index
is reserved for incomplete batches that cannot enter replay.

## Adaptation baseline and phase-graph checks

Agent-owned guide research reuses the same Native SIF writable workspace,
Safe PCE backend, single-guide evaluator and lossless training evidence writer.
The pinned AR program owns research decisions; its file-command bridge is
only a capability to invoke that fixed evaluator. The tool network policy also
blocks Unix sockets; use bounded control files in the existing output mount and
shared atomic saves rather than changing isolation. These control envelopes
are not Agent scientific outputs or scoring authority. Keep held-out case contents
off the research mounts. Verify the bridge through the existing startup tool's
`--workspace-write --preflight-only --pce-command` branch before inference;
do not solve a missing connection by exposing the Host project or running
evaluation in the Agent workspace. See [the method mapping](history/codex-pce-research.md#autoresearch-migration).

Long AR evaluations reuse the local Supervisor and shared batch submitter.
Completion is the configured count of atomic full guide evaluations; a normal
Native process exit is not scientific completion. Persist only the task's Native
session rollouts in a private runtime directory, bind them separately from the
temporary authentication home, and resume its explicit main ID. Owner slices
reuse frozen pending guides and PCE checkpoints; active workers prevent a second
owner submission. Runtime-source upgrades require a verified predecessor identity,
with scientific settings unchanged, rather than an unconditional resume bypass.
PCE's execution identity includes the shared Native source. Owner-only session
recovery uses `codex_session_runtime.py` around the existing transport so that
PCE's bound source and cached physical results remain compatible; a modified
PCE source cannot be treated as equivalent by changing only owner identity.

Identify the closest completed formal run before adapting a workflow. Compare
its actual Agent phase graph, configuration, worker dispatch and regression
tests; reusing low-level submission functions alone does not establish reuse
of the proven execution behavior. Change only the representations and evidence
semantics required by the new experiment.

Independent Agents in the same phase form one batch: prepare all manifests,
submit all unfinished indices through `SlurmTaskBatch`, then yield. Current
learning runs leave concurrency to Slurm without a project-level `%N` array
throttle; the configuration loader must not inherit a legacy numeric cap.
An explicitly approved operational storage throttle belongs in the existing
array mechanism, not a serial submit/yield loop.
Curator follows the complete validated reflection wave; conditional Refiner
follows Curator and precedes candidate evaluation. Each element remains an
independent fresh Agent.

Before launch, no-model tests must exercise the real entry-point wiring,
generated scripts and each role's actual Worker payload, including conditional
branches. Mock only external model/container/scheduler boundaries. Assert
whole-wave submission, ordered results, validation on reuse, failure feedback,
retry of failed indices only, preservation of successful output bytes, and no
counter commit on incomplete or invalid proposals. Passing callback-only
algorithm tests or a smoke that skips a branch does not verify that branch.

Preserve the baseline's operational-abort boundary. GEPA catches ordinary
proposal exceptions; exhausted Worker retries or integrity failures must use
the existing `OfflineReflectionBlocked` control-flow exception (or the
established abort callback), not become silently consumed learning iterations.

See `tests/test_optimization/test_hybrid_phase_waves.py` and the established
`test_hpc_proposal_agents_use_file_backed_reflector_waves_and_singletons` in
`tests/test_optimization/test_playbook_flow.py`.

Agent-wave task layout and array scripts are owned by
`src/optimization/hpc/phase_wave.py`, extracted from the formal playbook executor.
Playbook, Behavioral Checker and hybrid roles use this same implementation;
singleton roles are one-element waves. Callers supply scientific manifests,
role validation, modules and credential requirements. Submission/retry/resume
state remains exclusively in `SlurmTaskBatch`. Do not subclass an unrelated
learning proposer merely to borrow its script generator. Shared module changes
must enter each caller's source fingerprint and run its existing regression tests.

Safe PCE Reflector inputs use the same `manifest.json` required/optional contract,
not a second transport or a monolithic mandatory `pce_runs` field. Require the
current artifact, task, exact full Plans and submitted patches, scores/execution
states, every recorded model message and command/file-change event in order,
and all non-passing test entries. Index long tool bodies, full test reports,
pass lists and duplicate native/audit records into the unchanged original
archive with JSON pointers and value hashes. Unknown formats stay inline;
never replace behavioral evidence with a Host diagnosis or outcome-only summary.
Keep Curator's shared ACE core unchanged. Test both backends, repetitions,
unknown formats, required-file classification and altered/missing views through
the real Worker boundary. No-model replay proves fidelity, not complete model
reading; examine selective reads and truncation recovery separately at runtime.

Required/optional is a context-management strategy, not a claim that the present
partition maximizes learning. Keep original evidence accessible and refine the
partition through learning/trajectory analysis under a newly frozen input
contract. Required reads must continue in bounded sections after tool-output
truncation; an omitted tail is information loss, not a completed read. Inspect
actual tool observations and follow-up reads during smoke and learning audits.
File existence, hashes and a submitted answer do not prove complete reading.
Do not solve truncation by Host summarization, deleting evidence, or adding a
mandatory read-receipt subsystem.

Append-only evaluation logs may record the same completed execution again during
Controller replay. Log-row count is not a model-call or sample count. Audit
replay using the actual Worker execution identity and unchanged output bytes,
then reconcile metric calls, reflective case manifests and committed history.
Do not delete raw rows or collapse genuinely independent repetitions by task
and candidate alone. The [RPG v6 terminal audit](knowledge/rpg-smoke-v6-dataflow-audit-20261028.md)
demonstrates 13 logged observations but five executions without extra learning
credit. Stored equality and recorded core reads are distinct from comprehension.

Playbook and hybrid Workers share CLI parsing, archived retry feedback, output
envelopes and failure classification in `hpc/worker_contract.py`. Role dispatch,
input authority and scientific validation remain role-owned. Preserve raw Agent
completion before validation; distinguish output-contract failure from execution
failure, and retain the failure stage. Neither path may repair Agent output.

`ace_transaction.py` owns the common ACE order: collect and validate the complete
review batch, calculate pending attribution/history, curate, finalize/refine, then
commit the existing ledger. Playbook and hybrid supply artifact-specific callbacks.
Yield or failure before finalization must not commit evidence. No new retry,
checkpoint or ledger implementation belongs in this transaction helper.

After shared phase/Worker/ACE refactoring, use the closest terminal mixed-agent
smoke with a new identity and fresh output/task/workspace directories. Keep its
frozen development cases, prompts, seed, models and limits unchanged. Verify the
actual array manifest/script and journal: every independent Reflector must be
submitted before yield; Curator must wait for every validated review. Check raw
completions, failure stages, training-only counter commit, candidate evaluation
and final checkpoint/report. A non-improving candidate is a valid engineering
outcome. Conditional candidate validation or Refiner may remain unexercised;
report those coverage limits rather than changing selection or caps to force them.
Local tests establish contracts, not model-backed compute-node readiness.

Slurm client communication failure is not proof that a submission was rejected.
`hpc/slurm.py` distinguishes an unknown receipt from a definite scheduler error.
`SlurmTaskBatch` persists `SUBMITTING` before `sbatch`; an RPC timeout yields to
the existing submission-reconciliation path without advancing the attempt or
submitting a replacement. Reconcile by the same unique job identity using
`squeue`/`sacct`. An unavailable query is not an absent job; wait within the
configured grace window, then block with the diagnostic if still unresolved.
Validated atomic completed outputs remain reusable even when accounting is
unavailable. Illegal partitions and other definite errors still fail directly.
Do not hide a scheduler-database outage by changing experiment logic or resources.

Checker result ordinals are positions in the current visible list, not persistent
learning IDs. Project hybrid items to explicit consecutive rule_number values
while preserving conditions/guides and keeping internal IDs in learning artifacts.
Count/identity rejection feedback must report expected and received values and
the exact offending position. Test noncontiguous IDs and the real submission
correction loop; a single placeholder item cannot exercise this boundary. Host
must not silently remove extra results, renumber them or infer a final answer.

## Repository PCE dataset bindings

Repository Safe PCE datasets bind loading/serialization and the Runner's
evaluator through `src/pce_dataset.py`. Reuse the Verified config parser,
Worker, Runner phases, array generator, `SlurmTaskBatch`, checkpoints and
cleanup. RPG must not add another Worker/controller or backend selector.
Keep source/frozen image identities and per-case working directories explicit;
Agent task projection excludes evaluator/reference-only authority. Include
adapter and official evaluator source identities in execution fingerprints.
An old config or checkpoint is not reclassified as having used a new adapter.

Repository PCE may explicitly select
`execution.workspace_preparation: separate_slurm_v1`; omission retains the
historical inline path. Use the same PCE Worker, array generator, phase layout
and `SlurmTaskBatch`, not a second P/C/E controller or an Slurm dependency
wrapper. Submit independent Plan/Code/evaluator preparation elements together,
without model initialization or private provider environment loading. Each
element uses the established SIF copy/base checks; P/C additionally install
the accepted ancestor-only Git bundle. Evaluator preparation retains the
original SIF repository and runs no tests, reference patch or candidate patch.

Only a complete prepared tree is atomically published as
`hpc_tasks/pce_prepare/<fingerprint>/attempts/task_*/attempt_*/prepared_repository`.
Partial copies remain under disposable `workspaces`. A validated handoff binds
the frozen case/image/base, parent PCE checkpoint identity and exact target
attempt. After all required preparations complete, the original PCE Worker
claims separate trees by same-filesystem rename and disables initialization
copying. It keeps existing P/C/E order, Agent inputs, source guards, evaluator
patch order, scoring and atomic scientific checkpoints. Missing or mismatched
handoffs fail explicitly; never fall back to copying in an Agent allocation.
The fresh phase environment still performs ordinary mounts/HOME/tmp setup;
the PCE Worker still verifies the SIF, and the evaluator rechecks its base.

Preparation yield must preserve the previous failed PCE output until a retry
script is ready. A successful phase checkpoint skips that phase's repository
preparation on retry, without rerunning the Agent or rewriting its checkpoint.
Preparation retries have their own existing task-batch attempts and do not
consume a PCE attempt or a model call. Exhaustion stops the dependent PCE wave;
already prepared elements remain reusable evidence, not scored observations.
Preserve all failure and timing evidence. Routine idle cleanup retains unconsumed handoffs;
after terminal failure/completion and no active jobs, explicitly include them
in the same exact-path reclamation helper. Source arrays remain visible in the
top-level phase journal for Supervisor active-job detection.
Handoff/timing receipts stay in the private Host audit files; do not append
them as a new required Reflector/Curator input. Existing PCE scientific output
fields and raw Plan/patch/trajectory values remain unchanged. As before, GEPA
withholds batch scores and learning updates if any observation is incomplete;
do not drop the failed case or impute a zero to keep learning running.

Preparing three trees ahead of a PCE wave can increase peak bytes/inodes versus
sequential inline materialization. Check capacity for the complete ready wave;
do not silently add a concurrency cap or increase CPU/RAM. A new execution
wave waits for its preparation results before PCE submission; this separates
budgets and does not guarantee shorter total wall time. A new execution
identity and compute-node acceptance are required; old inline results are not
evidence that the new handoff ran successfully. No-model tests cover the real
executor/Worker path, idle cleanup, raw-output fidelity, checkpoint reuse,
failed-index retry and case-local preparation exhaustion.

Repository PCE may explicitly set `execution.pce_window_size` to a positive
number of physical case executions; omission/zero preserves the original full
wave. This approved storage window is independent of GEPA minibatch and
validation sizes. Prepare at most one window's three phase trees, run its
existing PCE array to completion/exhaustion, reclaim unused handoffs, then admit
the next window. Within each window submit every ready index together, without
adding an array `%N` limit. Return the complete ordered logical batch before
scoring or learning; no partial counter commit, failed-case omission or label
imputation is allowed.

Keep the original full-batch task/output/checkpoint paths and repetition IDs.
Only the existing `SlurmTaskBatch` state/scripts live under
`pce/<fingerprint>/execution_windows/window_<start>_<stop>/`; preparation identity
also binds that window's fixed indices, not its changing retry subset. Resume
validates/reuses completed windows without model calls. Before retry or window
advancement, reclaim exact unconsumed handoffs from stopped PCE attempts. If
their removal fails, yield for operational capacity recovery rather than
accumulating another window or changing saved scientific outputs. Receipts and
raw evidence remain intact. This is admission backpressure, not a new task
retry policy or an auxiliary completeness gate.

A case-count window is not a user-quota guarantee: different images have very
different inode footprints, and SIF-contained virtual environments may be part
of the copied repository. Check byte and inode headroom for the actual ready
window plus transient copies, result growth and safety margin. A filesystem
free-byte check or Slurm CPU/RAM allocation does not check Lustre user quota.
Do not silently omit environment files or remove caches to make a window fit.

The registered data adapter is not a readiness certificate: image acceptance,
prepared ancestor history, fresh evaluator calibration and compute-node
end-to-end validation remain separate. Tests must invoke the real shared Worker
and both the existing and new dataset paths, not merely a fake dataset callback.

Image digest/base checks also do not prove non-root repository materialization.
Exercise the real copy path: downloaded archives and generated build trees can
be root-only even when source and Git HEAD are readable. Retain exact failed-read
paths and do not ignore tar errors or silently omit files. A permission-repaired
image requires an explicit derivative identity, unchanged content verification
and renewed baseline/evaluator acceptance; never overwrite a frozen SIF.
Reuse the permission-only mode of `scripts/tools/build_codex_isolation_sif.py`
and its real-tool roundtrip verifier, rather than adding fakeroot or relaxed
copy rules to Agent/evaluator execution. Its explicit runtime-image binding
belongs to the dataset adapter; phase control and scoring stay unchanged.
For small-file-intensive image preparation, the same builder can use an
explicit node-local `--work-root`; do not assume `TMPDIR` overrides a builder's
explicit paths. Keep audits durable, verify the local parent copy, and publish
through a verified temporary file in the destination cache followed by an
in-cache atomic rename. Preserve the shared writer lock and all acceptance
checks. This is Host build storage, not an Agent isolation-policy change.

## Shared Agent backend entry

Use `src.agents.runtime.run_agent` for backend dispatch. Workflow code supplies
lazy role adapters over the established mini-SWE and Native Codex components;
only the selected adapter initializes its model, credentials and tools. Omitted
`executor` keeps mini-SWE. An unsupported or missing adapter fails explicitly;
there is no fallback or internal retry in this entry.

```python
from src.agents.runtime import run_agent

result = run_agent(
    model_config,
    mini_swe=lambda: existing_mini_swe_role(...),
    codex_cli=lambda: existing_native_codex_role(...),
)
```

| Component | Owns | Reuse boundary |
|---|---|---|
| `src/agents/runtime.py` | Backend selection, pinned Codex options, provider credential requirements | Reuse `run_agent`, `executor_name`, `codex_options`, and `credential_envs`; do not add per-workflow selectors or key guards |
| Role adapters | Task inputs, prompt rendering and submission validation | Reuse `pce_backend.py` for existing P/C contracts and `playbook_runtime.py` evidence/repository adapters for existing JSON contracts |
| `src/agents/_deps.py` | Existing mini-SWE model/Agent construction and action protocol | Preserve its tool loop and one-pass template handling |
| `src/agents/plan_submission.py` | Existing pure Plan checks, PCE submission checks and corrective feedback | Reuse in mini-SWE, Native hooks and final Host verification; never repair a rejected payload |
| `src/environment/source_access.py` / `src/agents/codex_hooks.py` | Shared source-command decision/refusal and thin Native hook transport | Reuse the classifier and denial observation; do not create backend-specific source policies |
| `src/optimization/codex_cli_runtime.py` | Existing Native CLI, SIF launch, private state, permission probes and raw artifacts | Keep this compatibility path; reuse its implementation rather than copying mounts, authentication or CLI arguments |
| `src/agents/output_contract.py` | Mechanical JSON-object parsing and contract errors | Preserve original completion evidence before validation |
| Workflow/Worker components | Phase order, retry/resume, checkpoints, sampling, scoring, evaluation and Slurm | Backend switching does not replace these components |

Return the selected adapter's original result and exception. Keep Plan, patch,
JSON and native trajectories intact; a common entry does not require translating
one backend's trace into another's format. Output format and repository access
are independent concerns; read-only learning/review requirements belong to their
role contracts. Tool interception and native event auditing remain inside the
existing execution adapters. Common dispatch does not imply identical tool
enforcement or silently change a caller's experimental policy.

When a caller enables the source-acquisition policy, both backends check the
same normalized command before execution. mini-SWE returns its existing tool
observation with `returncode=126`. Native Codex uses the supported `PreToolUse`
deny response with the same reason and policy code, allowing correction in the
same session. A hook process must not exit 126 to simulate a shell result:
Native denial is not an executed process or a rewritten native exit code.
Keep allowed tool inputs and all scientific output unchanged.

Native hooks load a read-only, Host-generated bundle containing the existing
classifier and its frozen parser dependency; they do not install dependencies
in a case SIF. Preflight the bundle and pinned CLI hook configuration before
inference. The PreToolUse decision governs the command before execution.
Hook logs are best-effort private diagnostics: missing logs, malformed receipts
or vendor-redacted CLI command exports do not invalidate a scientific output.
There is no post-execution command/receipt matching or Stop-receipt validator.
Raw native events and final responses remain unchanged; the existing role
validator still checks the actual Plan / patch / staged diff.
Policy execution errors explicitly deny the command with feedback, while
recording errors cannot change an allow/deny decision.
This is partial source-command enforcement, not a general network firewall:
dynamic execution and input to an existing shell are not equivalent to a newly
checked command. Inspect source concerns in a separate post-run review.
See the [parity audit](knowledge/agent-command-policy-parity-audit-20261023.md)
for historical engineering evidence, not current receipt acceptance rules.

Safe PCE final-submission errors are recoverable inside each backend's existing
loop: mini-SWE raises its non-terminating format error, while Native uses a
synchronous `Stop` hook to return the same diagnosis and correction
instructions. Original invalid submissions remain in the trajectory/receipt
audit. Independent role checks validate the exact final Plan or Coder patch
against staged bytes. Stop receipts are optional diagnostics, not an additional
completion condition. Missing source-command decisions remain an integrity
failure; missing Stop delivery does not invalidate otherwise valid content.
No new backend retry loop or extra PCE attempt is introduced for correction.

Repository PCE's opt-in `split_code_test_v1` contract has the Agent submit
one JSON envelope containing two exact strings, `code_patch` and `test_patch`.
The Agent stages implementation and leaves diagnostic/test changes unstaged;
new diagnostic files use Git intent-to-add. Both mini-SWE and Native Codex use
the same content validator and compare each string with its staged/unstaged
diff. Semantic classification belongs to the Agent: Host does not strip files,
merge patches, or reinterpret a file as a test by its path.
The complete test patch is retained beside the implementation in the Code
checkpoint/Worker output and required Ref view; only code_patch reaches the
official evaluator. Failed submissions and trajectories remain available for
learning. The transport does not introduce another log per patch or retry loop.
Use `configs/prompts/safe_pce_code_split_v1.yaml` for a new reviewed binding;
materialized configs freeze `code.submission_protocol` explicitly. Historical
`staged_diff_v1` configs remain readable and are not silently migrated.

Current Safe PCE (`direct_human_markdown_v5`) disables Host Agent step/cost,
command and whole-phase limits for both backends at the common PCE role
adapter. Record the effective policy in usage evidence. Retain the Worker/Slurm
deadline, task attempts and bounded repository preparation, evaluator and
runtime-validation operations. Older config fields remain loadable for
historical analysis; their Agent limits are not silently re-enabled in the
current path. Do not remove historical timers from unrelated legacy workflows
or reinterpret existing results. Provider/native tool limits remain backend
properties, not simulated equivalent limits.

### Tool-network policy across backends

PCE uses `container.network_disabled` for Agent tool networking on both
backends (default false). Verified and PolyBench retain their own evaluator
network policies; the Agent switch must not change evaluator behavior.
mini-SWE uses its existing Apptainer network setting. Native passes the value
as `CodexSIFExecution.tool_network_disabled` to the inner tool permission
profile, not to the entire container: CLI model/authentication traffic remains
outside the tool sandbox. Never replace this with Host firewall changes or a
whole-container network flag that cuts off the Native provider connection.

Isolated Native roles also disable built-in web search and Apps/connector
discovery with `web_search="disabled"`, `features.apps=false` and
`apps._default.enabled=false`. A denied shell socket does not constrain
service-side connector tools. These settings belong in the shared Native
command builder, including persistent/resumed sessions; preserve native
shell/file/delegation tools and provider authentication. The pinned CLI's
no-model feature listing verifies configuration support, not an end-to-end
claim that a model session has no external tools. See the
[official configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).

`_permission_options` in the existing Native runtime owns the generated
profile for both preflight and inference. Named profiles must not be mixed
with legacy `--sandbox` settings. Explicit read-only and writable policies
share network handling without broadening filesystem permissions. Evidence
roles and hybrid SWE-chat repository inspection disable tool networking;
repository JSON roles retain their mini-SWE counterpart's enabled-network
policy plus the existing source guard. An omitted Native value preserves its
legacy role default rather than inheriting another experiment's policy.

For an explicitly disabled policy, preflight the real tool sandbox before
inference. A loopback socket must fail with permission denial; connection
refused, timeout, or a missing success marker is not proof of isolation. A
failed probe blocks the attempt before model use and retains its diagnostics.
Record the configured tool policy in raw execution metadata. Reuse
`verify_codex_sif_startup.py --tool-network-disabled` for the same production
boundary; a login-node permission probe is not compute-node/SIF acceptance.
See the [official permissions contract](https://learn.chatgpt.com/docs/permissions).

Before adding another workflow, check the existing role adapters first. A new
submission contract may need a thin adapter, but not another Agent loop,
credential loader, sandbox implementation or workflow controller. Shared module
bytes must enter every affected execution fingerprint. Test selected-backend
laziness, mixed-role credentials, unchanged raw results and failures, and real
Worker dispatch across existing callers. A new permission capability additionally
requires a no-model probe under the same pinned CLI and compute-node boundary
as inference; mocked command assertions alone are insufficient.

## Cluster resources

Safe PCE may serve as a learner's evaluation backend without replacing its
ACE/controller lifecycle. Keep scientific task adapters separate from transport:
dispatch existing PCE executors/Workers, retain the top-level
`run_dir/hpc_tasks/<phase>/<fingerprint>` layout, and submit all independent
cases/repetitions in one array. A nested task root can hide active workers from
the shared supervisor and cleanup checks even when individual tasks run correctly.
Test that path/whole-wave contract through the real executor entry point.
See [`safe-pce-ace-gepa.md`](history/safe-pce-ace-gepa.md) for the task-specific boundary.

| Cluster | One-CPU task request |
|---|---|
| Iris | 1 CPU / 4G |
| Aion | 1 CPU / 1750M |

Check both supervisor/controller and Agent YAML settings. Verify actual
`AllocCPUS`, `ReqMem`, `AllocTRES`, and `MaxRSS` with `sacct`. Aion can raise CPU
allocation when more memory is requested: a nominal 1 CPU / 4G request was
allocated 3 CPUs. Do not increase memory as an implicit OOM workaround.
Compute-node probes must initialize the module environment (login shell) and
read their scripts from a shared path. Login-node `/tmp` is not shared with
compute nodes; a successful upload there does not make a Slurm job runnable.
Lightweight login coordinators reuse the shared lifecycle's explicit modern
interpreter (`python3.11` on Iris). Do not assume that login `python3` or
the `module` shell function matches the compute-node environment.

## Frozen repository history

Playbook cluster migration can retain the exact scientific run and checkpoints.
`hpc_submit_batch.sh` passes the explicit launch `--cpus`/`--mem` to Playbook
Agent scheduling via `VIBE_PLAYBOOK_AGENT_CPUS`/`VIBE_PLAYBOOK_AGENT_MEM`.
Only 1 CPU with 4G or 1750M is accepted by this deployment override. It changes
neither frozen YAML nor model inputs, prompt hashes, candidate state, or task
fingerprints. The controller logs effective resources; verify generated Agent
SBATCH requests too. Use a new supervisor transport identity, never concurrent
controllers for the shared run. Archive failed attempts and exhausted transport
state before reopening; retain completed outputs and optimizer checkpoints.

Use `src/environment/repository_history.py` across all repository-aware Agents.
`RepositoryHistoryCache` stores bundles under the shared SIF cache's sibling
`repository-history-cache-v1`. Identity is policy + SIF SHA-256 + base commit;
validation checks the manifest and bundle hash.

Prepare missing bundles before submitting Agent waves, using the existing
cache builder on a compute node for substantial packing. Explicitly approved,
bounded smoke preparation (eight cases, serial) may run on login; no aggressive
GC, concurrent packing or Agent execution is allowed there. It packs the base ancestor closure with one
thread and a 64m pack window. Reuse existing verified artifacts. Repo Checker
and Repo Reflector require prepared bundles and fail before wave submission
if one is missing or invalid; they must not build or repack as a fallback.

Each Agent installs the bundle into its own disposable worktree with
`install_repository_history_bundle`, records installation evidence, and calls
baseline restoration with `prune_future_history=False`. Never repeat legacy
`git gc --aggressive` in Agent attempts. The legacy ACE path caused repeated
Matplotlib preparation OOMs even with 4G, before model execution.

## Isolation, audit, and artifacts

GEPA source preparation must validate the initialized submodule in each new
worktree, not only the parent Git status. `git worktree add` and `git archive`
do not materialize submodule sources. Initialize only `third_party/gepa` at
the parent's pinned gitlink. The shared GEPA source preflight is used by both
Supervisor and submit wrapper; missing, wrong-revision or tracked-modified
sources fail locally without fetch, Slurm submission or automatic retries.
Exports require the vendored files and preserve their source fingerprints.
Compare the checkout directory's filesystem identity with Git's top-level
directory, not just path spelling: case-insensitive macOS aliases can otherwise
falsely report an initialized submodule as missing. This must not weaken the
pinned revision, tracked-modification or incomplete-source checks.

A missing runtime manifest after Controller submission is not a fresh run.
Supervisor must inspect the recorded Controller job before cleanup or another
submission. A terminal failed/OOM/completed-before-initialization job is retryable;
CANCELLED is respected. Pending, running or unavailable accounting waits without
submission. Supervisor retries ordinary Controller and staging errors, preserving
the same frozen launch identity. Confirmed provider/capacity or task-budget
exhaustion stops.
There is no total-submission cap or one-shot named recovery exception.
A Supervisor state-write retry retains the acknowledged job ID in memory and
retries only that save, never repeats the submission.
Supervisor and read-only status share `hpc_runtime.task_state_paths`: enumerate
ordinary batch state and execution-window state at their fixed depths, never
recursively search disposable repositories or environments. Status runs with
the same cluster-specific modern login interpreter as lifecycle helpers;
Iris's bare `python3` is not that interpreter. Test both transport layouts and
concurrent workspace disappearance without adding a second state authority.

Curator lineage is historical provenance, not a list of currently active rules.
An unchanged retained bullet must preserve its content, counters, category and
lineage exactly, even when its ancestors were removed by earlier revisions.
Only newly created bullets must reference input IDs from the current proposal
and begin with zero counters. Revalidating retained ancestry against active IDs
blocked a valid later ADD-only proposal; regression coverage lives in
`tests/test_optimization/test_curator_lineage.py`.

- Reuse Apptainer phase-local repository, HOME and /tmp isolation and masks.
- Start Agent source auditing after Host baseline preparation and before the
  first Agent action. Preserve Host preparation evidence separately.
- Persist raw Agent completion before Host output validation. Invalid Agent
  outputs use attempt retries; never silently rewrite experimental artifacts.
- Keep operational failures separate from scientific labels and scores.
- A mini-swe Checker is an interactive session: one executable Bash block,
  then an actual environment observation. Rejected replies execute nothing;
  their claimed findings are not tool evidence. Define the interaction and
  tool-observation semantics once in the shared `DEFAULT_ACTION_PROTOCOL`,
  appended to mini-swe's system message. Checker task prompts do not repeat
  this protocol. Shared parser feedback reports the rejected block count and
  non-execution; it is recovery feedback, not a second normal-input protocol.
  Native Codex roles do not receive the mini-swe protocol.
  Recovery feedback instructs the Agent to resend the current rejected step in
  one Bash block to obtain real observations. Earlier successful observations
  remain valid. The Host never invents results for rejected actions.
- In DeepSeek thinking mode, explicitly pin the requested effort rather than
  inferring it from temperature (which the provider ignores). The mini-swe
  adapter sends `thinking` and `reasoning_effort` in `extra_body`: older
  LiteLLM DeepSeek mappings can turn an effort into enabled thinking while
  dropping the effort itself. Verify the serialized request with mocked HTTP.
  Our mini-swe path uses text Bash actions, not API `tools`; DeepSeek's
  requirement to round-trip reasoning for native tool calls is not applicable
  to this transport. Keep submission in `content`, separate from provider
  reasoning. Sending-time self-check lives only in the shared action protocol.
- `repo_checker.observation_contract: executed_tools_v1` enables a Host-owned
  journal of Agent tool calls. After raw completion is saved, Worker and
  Controller reject repository citations if no successful nonempty tool
  observation preceded submission. Host setup, terminal submission and Host
  artifact reads do not count. Issue/Plan-only judgments need no tool call.
  This is a minimal provenance check, not semantic verification of citations;
  a successful tool call does not prove that every cited fact was inspected.
  The contract is opt-in for new mini-swe Checker evaluations; historical
  outputs without this journal are not relabeled as satisfying it. Host
  retries invalid artifacts and never repairs the JSON or overwrites the
  saved completion during post-completion validation.
- Preserve frozen run configs; fixes receive a new run identity. Import only
  fingerprint-verified compatible completions, never relabel old outputs.
  Paired observations may repeat across pair slots. Import selection must be
  outcome-blind: prefer the matching task slot, then earliest completion and
  path order. Preserve raw output/trajectory and record source hashes. Do not
  interpret "resume" as restarting search from Seed: exact-input Agent imports
  alone do not preserve optimizer lineage, RNG or counter history. If a failed
  proposal consumed an iteration, explicitly recover that pending transaction
  from a hash-pinned backup. Preserve the candidate pool and post-draw RNG; replay
  the original draw without advancing it again. Never add replayed prefix
  iterations to the original run's completed-iteration count.

The authorized paired v1 iteration-7 recovery uses
`scripts/internal/prepare_pending_playbook_resume.py` and
`src/optimization/pending_playbook_resume.py`. This is a documented exception
to requiring a new scientific run identity for a source fix: the original YAML
is unchanged, source migration is allowlisted by exact hashes, and all replaced
Host state files are backed up. Raw Agent outputs, candidates and the existing
counter ledger are not rewritten by preparation. The normal proposer applies
the pending counter events idempotently during resumed execution.

The same preparation tool supports `completed_rejected_candidate_screen_v1`
for a one-proposal diagnostic that completed with a rejected candidate. It
hash-verifies the original parent, draw, proposal and both cached screens,
archives the completed result and state, then reopens that exact proposal.
Only the candidate screen cache is invalidated. Original raw Agent outputs,
parent validation/frontier, post-draw RNG/sampler and counter ledger are
preserved. Pending replay reuses Ref/Cur without inference and must produce
the same rule IDs, text and counters. Its new config fingerprint creates a
fresh candidate Checker batch. This is explicit re-evaluation with changed
Checker execution, not a new learning iteration or a matched-Checker comparison.

## Lifecycle and cleanup

### Global training feedback

`global_counter_ledger.json` schema 2 retains helpful, harmful and neutral
counts plus validated training Reflector explanations. Schema-1 ledgers load
without changing their old counts or inventing missing historical explanations.
For compatibility, helpful/harmful still count the first non-neutral attribution
per normalized rule text and training pair; neutral counts once per pair
separately. Distinct contextual observations are retained even if those counts
do not change. An exact replay does not duplicate observations or counts.

The normal proposer commits feedback after a structurally valid proposal,
before GEPA selects or rejects that proposal. A rejected candidate therefore
still contributes training feedback. An invalid Agent proposal does not commit
pending feedback. Validation/test evaluations never update this ledger.
Curator conclusions are not inserted into Reflector history.

Each historical event links its Reflector report and Checker checklist context
by SHA-256, and records the training-input hash. Reports and checklist contexts
are stored once in the ledger. The input hash identifies existing evidence;
it does not replace the original Checker/Code/evaluator artifacts, which must
remain retained. Curator must read `rule_feedback_history_index.json`, which
maps current bullets to counts and historical observation counts. Complete
explanations and contexts remain in `rule_feedback_history.json`, available for
targeted reading rather than requiring the entire growing history in context.
Events for unrelated rules are not exported. Historical
assessments can disagree and are not permanent facts. Changed rule text starts
with zero counters, as before. No counters or history are exposed to Checker.

Frozen recovery still verifies and reuses pinned Ref/Cur outputs; the history
callback must not accidentally bypass that reuse. If frozen counted inputs no
longer match a new counting policy, stop rather than rewrite experimental data.

### Artifact lifecycle

Submission filters must distinguish root-level artifacts from source packages:
an unanchored rsync exclusion `output` also removes `src/output/`. The shared
batch wrapper normalizes that root-artifact filter to `/output` in its
launch-local effective config; a real-rsync regression test checks both paths.
The same effective config excludes `/.local`, including private worktree
recovery archives and operator evidence. Git ignore rules alone do not control
this rsync. Keep those files out of code staging, without modifying the
explicitly staged scientific input snapshot or the user's global config.
Reuse fixed-worktree staging and the existing `ulhpc-submit --no-sync` path.
For bounded diagnostic source exports, verify the staged source hash inventory and a
lightweight entry-point import before compute submission; do not install
dependencies or change the user's global sync configuration to mask missing
source files.

Cross-run checkpoint imports must name a verified authority. Use an absolute
scratch path for remote run authorities. A project-relative path is permitted
for an explicitly staged, hash-pinned frozen checkpoint snapshot and resolves
against the project root. A sibling path under a staged worktree's `output/`
does not imply that the prior remote run is visible there.

Evidence-container configuration is shared: Repo Reflector uses the repository
environment, but Curator still uses the repository-free evidence runtime.
Do not remove a field after checking only its namesake Agent. Follow all worker
call sites and test actual launch configs through worker dispatch to environment
construction (mocking only containers and models). Evidence Agents default to
the shared `container.sif_cache_dir`; old `reflection.evidence_*` settings are
supported overrides. Validate required environment settings before Agent waves.

Backend adaptation follows the [shared Agent entry](#shared-agent-backend-entry)
contract above. The details below specify the existing Native execution boundary.

An Agent role may select the `codex_cli` executor instead of mini-swe. Learning
and review roles use the read-only JSON contract below. The opt-in Safe PCE
Planner/Coder extension uses the same runtime with a phase-local writable
repository and text/artifact submissions; its exact exception is documented in
[`knowledge/safe-pce-codex-agent-acceptance-20261023.md`](knowledge/safe-pce-codex-agent-acceptance-20261023.md).
It does not make learning or review repositories writable.
The
production Codex role entry point requires task-scoped SIF execution; it must
never fall back to Host execution. Codex runs are ephemeral, with read-only
scientific input mounts, receive prompts over stdin, ignore user configuration and repository
instructions, disable project-document injection, and persist both JSONL
events and the terminal message before Host validation. Slurm owns the process
wall-time; do not add a second Host timeout. Subscription authentication stays
in the user's private remote Codex state. Reflector uses the case SIF and the
same disposable frozen-base worktree/prepared history bundle as mini-swe;
the repository and its own pair evidence are read-only mounts at `/testbed`
and `/evidence`. Repository-free roles use the prepared evidence SIF with only
their own evidence bundle at `/evidence`; a missing SIF fails without pulling.
Disable automatic home/cwd/hostfs/site bind paths and remove inherited
Apptainer/Singularity mount/environment overrides. Never bind an entire run
root, scratch, home, staging tree, or attempt directory. Reject symlinks in
evidence bundles. Each call owns temporary HOME, Codex state, tmp and output
mounts; only the raw final response is copied back, byte-for-byte, before
cleanup. Raw output symlinks are rejected. Version, outer isolation preflight,
inner sandbox preflight and inference run inside the same SIF boundary.
Production uses Apptainer plus `codex exec --sandbox read-only`, never
`danger-full-access` or a fallback to Host execution. The private bare CLI
transport is for unit tests only. Do not enable host root, host-wide
capabilities, or privileged mounts.

Writable calls use a named `vibe-workspace` permission profile, extending
`:workspace` with phase-local Git-index and output writes. The sandbox probe
and inference receive the same generated profile configuration; do not combine
it with legacy `sandbox_workspace_write` options or invent a `:workspace-write`
built-in profile. Read-only production arguments remain unchanged. A private
temporary Git index exercises actual staging without changing the Agent's
index. The existing startup verifier also accepts `--workspace-write
--preflight-only`; it never calls a model in this mode. CLI configuration
errors use the existing Worker `retry_disposition` hook to block rather than
repeat an identical unsupported configuration. See the
[shared-entry acceptance](knowledge/agent-runtime-entry-acceptance-20261023.md)
for the regression scope and remaining compute-node verification boundary.

Before executing Codex, `codex_private_mount.py` creates a new unprivileged
user namespace mapping the same nonzero numeric UID/GID, then a new mount
namespace, and makes its mounts recursively private. This clears Apptainer's
unbindable root attribute only inside this disposable namespace; exec drops
its namespace capabilities. Bind only `/dev/full:/dev/full:ro`, not Host
`/dev`: contained Apptainer's minimal device tree otherwise omits a device
required by bubblewrap. Both conditions are necessary on the tested Iris
runtime. Resolve the Python interpreter inside the frozen SIF using the same
production mounts and clean environment. Prefer the historical case/evidence
path when executable; otherwise use the image's own `python3` and record its
absolute executable in `codex_sif_interpreter.json`. An explicit interpreter
override must fail rather than fall back. Never resolve image executables with
Host PATH, install a missing runtime, or bypass a failed preflight. The existing
startup verifier uses this same resolved interpreter and accepts the case's
frozen repository cwd, including `/testbed2`. Any preparation/preflight failure
aborts before inference; do not silently disable the inner sandbox.

Before each production call, a no-model probe confirms the current evidence is
readable, Host evidence/parent/attempt/home/cwd paths are hidden (including
through visible `/proc/*/root` paths), inputs and image paths reject writes,
and the per-call HOME/state/output/tmp mounts permit writes. It also checks
non-root execution, zero effective capabilities, and host environment removal.
Checks are recorded in the preflight trajectory; failure aborts before inference.
These checks establish task-local filesystem isolation on the tested runtime,
not protection against arbitrary kernel exploits or hostile images.

There is no new project URL firewall. Guarded Native tool calls use the shared
source classifier through `PreToolUse`, not `ApptainerEnvironment.execute`.
Enabling that guard does not impose another caller's network-isolation policy.
The transient login copy in `/codex-state`
must be available to Codex, and tools in the same container can read it; never
describe SIF as credential isolation or an exfiltration-proof boundary. Its
source authority and other runs' authentication/session state remain unmounted.

The pinned standalone Codex release requires both `bin/` and its sibling
`codex-resources/` inside the SIF. Bind only these two release directories
read-only, preserving their relative layout; binding only `bin/` loses the
bundled `bwrap` sandbox launcher. Require that launcher to be executable. Select the private
HOME with Apptainer `--home source:/agent-home`,
not `--env HOME=...` (Apptainer refuses that override).

Before resuming a migrated smoke, run
`scripts/tools/verify_codex_sif_startup.py` on a compute node with the prepared
case and evidence SIFs. Both no-model preflights must succeed before either
minimal model call. Verify real shell-tool reads and final JSON, retain the
report and native trajectories in a separate run-state operation directory,
and never overwrite a previous verification directory. This transport check
uses synthetic input, not a scientific pair or a GEPA iteration.
`--outer-isolation-only` checks only the outer filesystem boundary;
`--preflight-only` additionally verifies the pinned CLI, inner read-only sandbox,
production CLI flags, SIF interpreter and inner write denial without calling
a model. Both modes spend no model quota.

Compute-node checks on 2026-09-27 found an additional blocker on Iris kernel
`4.18.0-553.146.1.el8_10.x86_64`: both the case SIF and evidence SIF fail
Codex's nested bubblewrap root bind with `Invalid argument`. Explicit user
namespaces, temporary overlays, and the system bubblewrap 0.4.0 did not fix
it; the optional legacy Landlock backend failed to apply restrictions too.
These initial tests reached no model calls and did not fix the actual two-part
mount/device cause. The later namespace-plus-device matrix verified both SIFs
with inner read-only tools in job 6047182. The stronger boundary check in job
6047192 passed eight checks (8 seconds, MaxRSS 89212K, no inference).
Reports are retained in `operations/codex-bwrap-rootbind-20260927-v3/` and
`operations/codex-bwrap-fixed-verification-20260927-v1/`. The former outer-only
transport was diagnostic/interim, not the production default. A no-model check
still does not prove real shell-tool inference. Initial diagnostic reports
are under the canonical run-state
`operations/codex-sif-{startup-verification,mount-diagnosis,landlock-diagnosis,system-bwrap-diagnosis}-20260927-v1/`
directories.
The first outer-only check (job 6047129) passed for the case and evidence SIFs
in 4 seconds, with MaxRSS 45044K and zero Codex/model sessions. Reports are in
`operations/codex-sif-outer-verification-20260927-v1/`. This is a representative
mount test, not an audit of every scientific case or future image.
The revised production preflight passed for both images in job 6047132
(6 seconds, MaxRSS 53836K): pinned CLI 0.155.1, outer isolation, outer-only
CLI argument parsing, and the case/evidence Python interpreters. It also made
zero model calls; its report is in `operations/codex-sif-outer-verification-20260927-v2/`.

Production nested transport verification passed in Iris job 6047235
(59 seconds, 1 CPU / 4G, MaxRSS 325696K). Both case and evidence images passed
outer isolation, inner sandbox startup and write-denial checks. Each then
completed one fresh GPT-6 Sol/high session with a successful shell-tool read
of a synthetic nonce and matching raw final JSON. No GEPA search was resumed.
Report and native trajectories are retained at
`operations/codex-sif-nested-startup-verification-20260927-v1/`; the report
records SHA-256 for the runtime and namespace launcher. This proves the tested
two-image transport, not every scientific image or credential isolation.

Codex JSONL tool events remain the vendor-exported trajectory, not a guarantee
of byte-identical execution inputs. Guarded calls retain original commands in
mode-0600 PreToolUse records and compare them with the native execution events;
they do not collect or require execution-after callbacks.
For guarded calls,
`source_access.jsonl` additionally records decisions from validated Native hook
receipts; preparation-only or historical logs must not be represented as that
coverage. SIF file isolation does not add an HTTP filter or turn these partial
logs into a complete source-access audit. Verify actual
mount isolation and the selected Codex transport on a compute node
with the startup verification tool before a migrated smoke. Local mocked tests
are not that proof.

Native Codex under Slurm must use the exact CLI pin in its reviewed config and
matching compute-node evidence. Historical CLI 0.156.1 failed to build its
bubblewrap sandbox under Iris's nested private `/tmp/<job-id>`; the old Host
runtime therefore pinned 0.155.1. A larger version number or a login-node CLI
check does not establish SIF compatibility. Concurrent Codex processes must not share mutable
`$CODEX_HOME/tmp` or `shell_snapshots`: 12-way Slurm execution exposed cleanup
races that removed another process's sandbox launcher. Each Agent therefore
receives a distinct private `CODEX_HOME`; task history, tmp and snapshots are
never shared between calls.

Authentication lifecycle is owned by the existing Codex backend, not PCE or
GEPA. The user-selected temporary policy of 2026-10-24 restores the successful
formal-run design: read the configured private auth source, create a separate
mode-0700 `CODEX_HOME` for each call, and put a mode-0600 auth snapshot inside.
Calls sharing a source may overlap. There is no whole-call auth lock, shared
lease, source write-back, or change to ordinary Slurm array/wave submission.
Keep existing source-cache validation, SIF boundaries and exact raw artifacts.
Normal/exceptional exits remove only the current call's temporary state.

This explicitly accepts a temporary authentication risk, not a durable refresh
solution: CLI refreshes in a private copy are discarded, and copies of one OAuth
session are not refresh-independent. Do not claim that short-call success proves
long-running or high-concurrency safety. Keep the remote source login fresh and
perform manual login/logout only with calls inactive. mini-SWE/API remains the
standard backend; no Codex API-key branch is introduced. See the
[parallel-auth decision and evidence](knowledge/codex-parallel-auth-20261024.md).

The backend neither reads nor removes sidecars left by the superseded lease
implementation. Do not automatically promote their credentials or delete them
as experiment cleanup. Inspect privately, with the exact owner inactive, before
any separately authorized recovery/cleanup. SIGKILL can also leave a call's own
temporary directory; another call must never reclaim it as a shared lease.
No credentials or credential digests may enter commands, configs, logs, staged
evidence or retained experiment artifacts.

### Private results and post-run credential review

The preceding prohibition is an input/operating requirement, not permission
for the Host to rewrite evidence. Provider credentials remain in private local
or HPC environment/auth files; those files are legitimate authentication
authorities, not experiment outputs. Do not move, scan, stage or delete them
as result cleanup. Preserve the existing per-call auth lifecycle and the
documented `/codex-state` visibility limitation above; SIF isolation is not a
claim that shell tools cannot read their own call's auth snapshot.
Authorized Codex maintenance may inspect private credential state when needed.
That access is not permission to publish it, echo secrets into diagnostics, or
add credentials to scientific input bundles; credentials stay on local/HPC
private storage, outside Git.

Host audit persistence uses `audit_record`: scientific outputs, raw exports,
errors, counters and token statistics are copied without credential-shaped
keyword/value substitutions or content-based completion rejection. The old
`redact_sensitive`/`redact_agent_record` aliases and URL-query substitution
have been removed; private raw records stay private. CLI vendor redaction is not undone. Neither
this policy nor private log retention certifies absence of credential exposure.

Keep results under `output/<dataset>/<run>/` (remote authority:
`/scratch/users/$USER/vibe-coding-planning/run_state/output/`). Per-task
trajectories, patches and Slurm logs stay inside that run; standalone local
diagnostics use `logs/`, `trajectories/`, `patches/`, or an ignored output
subdirectory. Supervisor state/logs use `.local/hpc-supervisor/`; operational
reports may use the existing remote `run_state/operations/` authority. These
are output conventions, not a machine-wide path whitelist: private auth state,
temporary phase workspaces and explicit historical/configured report paths
still exist. `.gitignore` excludes these local result roots and has a `*.log`
backstop. Ignore rules do not untrack files or prevent forced additions; inspect
staged paths before commit. Only reviewed summaries/manifests/hashes belong in Git.

The shared artifact policy adds `.vibe-private-artifacts` directory metadata.
All descendants inherit private status; retain this marker when copying result
directories. The marker and a local ignore file are separate from scientific
payloads: no Plan, patch, JSON or trajectory bytes are annotated or rewritten.
This is best-effort publication bookkeeping, never experiment validation.
Missing/unwritable metadata and unsuitable targets return without raising or
changing Agent inputs, scores, retries, checkpoints or learning decisions.
Scientific writers create their required directories independently and retain
normal errors if the actual scientific output cannot be written.
Shared task-batch creation, PCE attempt/checkpoint roots, audit/JSON writers at
conventional output paths, learning run creation, Safe PCE input preparation
and Supervisor log creation use this module. Custom
result writers must call `mark_private_artifact_dir` on their exact output
directory. Existing historical directories are not retroactively certified.

Persistent-output directory links are part of the established HPC staging
contract. Resolve their target before adding private metadata; do not reject
the run merely because its configured output directory is a symlink. Apply
the existing home/filesystem/checkout-root exclusions to that resolved target
before writing; unsuitable targets are skipped, not run failures. Preserve the
link and any existing metadata, and keep all
scientific payloads unchanged. Regression tests must cover this layout through
the real PCE/ACE entry and checkpoint path, not only standalone marker calls.

Keep publication metadata outside Agent-mounted evidence and repository roots.
It is not a required/optional evidence entry, prompt field, learning record or
candidate attribute. Test actual P/C transport inputs, learning evidence bundles
and SIF bind sources, including marker-write failures. Do not filter raw Agent
text merely because it mentions a marker or an ignore file.

Directory metadata travels only with its directory. Moving a single unmarked
JSON or patch elsewhere does not preserve that protection; global log filename
patterns still apply. This directory-level protection is intentionally sufficient
for the project's accidental-publication threat model; no moved-file registry
is added. Git ignore is path-based and cannot reject an already committed
payload at push time. There is no installed pre-push gate here, and the runtime
marker must not be described as one.

Before every commit, inspect the staged diff and run
`conda run -n mini-swe python scripts/tools/check_commit_safety.py` in that
checkout. It checks actual index bytes, inherited markers on disk or in the
index, conventional private paths and likely credentials; forced additions are
not exempt. `--worktree` additionally checks pending nonignored changes before
staging. Reports contain paths/detector names, never secret matches. The
credential detectors are shared with post-run review, but Git protection is a
commit-time gate, not an experiment failure or an evidence filter. This is a
required review command, not an installed Git server/hook or protection against
deliberately bypassing review/removing metadata. A copied unmarked payload
outside known private roots cannot be identified reliably from its content.
Reviewed public summaries should be written separately, not force-added from
private result directories. Review cannot certify the full Git history.

After execution, run `python -m scripts.tools.review_credential_exposure
--run-dir <one-result-root>` through the required Python environment. It
writes `credential_review/report.json` inside that root, reporting candidate
locations/detectors without matched values, snippets or credential digests.
It does not load private auth files or follow symlinks; excluded directories,
unreadable files and heuristic limitations are explicit. Findings do not alter
evidence, scores, retry decisions or experiment status. Review confirmed
exposure privately and rotate affected credentials as appropriate before
publishing material. A zero-finding report is not a leak-free certificate.

Reuse `raise_for_permanent_provider_error` for mini-SWE and Native Codex. A
permanent auth/billing/quota failure exposes `retry_disposition=block_run`; the
shared Worker failure contract and existing PCE Workers propagate a blocking
operational output. It cannot become a scored unresolved Plan or a partial
learning update. Classify Native CLI diagnostics/error events, not successful
Agent prose or repository tool output that happens to mention authentication.
An expired/reused refresh token requires a fresh private login; retries cannot
repair it. The
[official managed-auth guidance](https://learn.chatgpt.com/docs/auth/ci-cd-auth)
recommends persistence and serialized use; the current temporary policy knowingly
does not provide those guarantees.

Before inference, the worker checks the exact CLI version and verifies both
isolation boundaries using the same isolated environment as the real call.
Evidence-backed Codex roles must read their immutable evidence manifest and
required evidence files. The Host computes the manifest SHA-256 directly and
records it separately from Agent output as `host_evidence_manifest`; this proves
file identity, not Agent reading or comprehension. Preserve the effective prompt,
raw tool events, and terminal response for evidence-access audit. Do not require
the model to transcribe a hash or silently remove fields from its scientific
output. A failed preflight or invalid Agent output remains an operational failure
eligible for retry, never an empty scientific decision. Never bypass the SIF
preflight or let the Host repair semantic Agent output. A recovery after failure may
import compatible completed Checker outputs, but must restart at the Reflector
boundary and exclude the invalid Reflector and Curator artifacts.

For ACE-style playbook maintenance, semantic edits belong to the Curator. The
Host may apply tags, allocate IDs, validate schemas, execute operations, record
lineage, and enforce deterministic whole-bullet length pruning; it must not
rewrite rule meaning. `UPDATE` and `MERGE` create new evidence units with new
IDs and zero helpful/harmful counters because their text has changed. The
replaced IDs remain in lineage. `ADD`, `UPDATE`, `MERGE`, and `REMOVE` are the
current names; historical `REVISE` and `DELETE` are replay-only aliases.

An output schema option must reach both validation sites: the Slurm worker's
atomic-completion validator and the Controller's completed-output revalidator.
Regression tests must exercise reuse of durable outputs, not only worker checks.
Persist the raw completion before Host validation; reject/retry malformed
content without silently repairing it.

### Current paired evidence contract

The current binary ACE-style Reflection uses key insights, their basis and
bullet tags. Full recorded Checker messages/tool results are separate immutable
per-side `checker_trajectory.json` inputs. The evidence manifest distinguishes
available, recorded-empty and unavailable source traces; absent investigation
must never be fabricated. Metric outputs do not expose these traces to Checker.

Curator evidence lives under `curator_evidence/<content-fingerprint>/`.
`counted_playbook.json` and `reflection_index.json` are required inputs; the
current ACE index includes all key insights, basis and tags. Full records remain
in `case_reflections.json` as audit evidence. These are proposal-local inputs,
not a global mutable knowledge index. The selected prompt contract, not a
historical field name, determines required reading and output fields.

`ace_evidence.py` owns this Curator layout for both formal playbook and hybrid
callers. Experiment adapters supply artifact content, reviews and ledger
identities; they must not replace the required/optional structure with a single
large Agent input. Keep complete current diagnoses, insight bases and attribution
explanations in the required core. Raw records and growing historical reports
remain losslessly indexed for targeted lookup. Preserve local-reference mapping
and semantic-version history joins. A Worker transport manifest is not an Agent
reading bundle and does not need a new control-flow implementation.

Input-layout regression tests must include 16/24-case minibatches with multi-MB
raw investigations, compare the shared ACE core, recover every Ref field and raw
record, and exercise real Worker/runtime wiring with only external boundaries
mocked. Passing these tests proves evidence availability, not model comprehension;
inspect required-file access and truncation recovery in model-backed trajectories.

A frozen one-proposal diagnostic can pin the original ordered minibatch IDs and
hash-verified Checker checkpoint. It initializes the existing GEPA sampler;
it does not replace sampling or imply recovery of the original optimizer state.
A genuine search resume must preserve lineage, RNG and counters as described above.

### Historical linked/Level contracts

Earlier configs explicitly enabled `reflection.fact_links`,
`reflection.distilled_curation`, `curation.evidence_contract: distilled_v1`
and `curation.self_check_contract: lightweight_v1`. They required linked side
findings, per-operation checks and case-specific Level evidence. These remain
versioned replay contracts, not current binary ACE requirements. Level and ACE
utility counters were distinct even in those runs; counters never represented
permanent rule severity. See the dated contracts in
[offline-gepa-playbook-redesign.md](archive/mixed-design/offline-gepa-playbook-redesign.md).

The runner's top-level task string is part of the effective prompt. Check it
alongside the selected prompt bundle; legacy task strings must not silently
override a new learning target.

Third-party GEPA catches proposal exceptions. When operational abort is enabled,
check recorded proposal failures at the next stop callback as well as after
optimization returns; otherwise a failed Curator can consume further iterations.

Reuse `hpc_supervisor_service.py`, `hpc_resume_loop.py`, `hpc_runtime.py`, and
`SlurmTaskBatch`; research sampling must not create another transport stack.
Submission workdirs and phase workspaces are disposable. Frozen inputs, SIFs,
history bundles, candidates, trajectories and results are retained authorities.

Cleanup options are opt-in. Reclamation requires observing no active related
jobs. If the supervisor exits before terminal observation, its final cleanup
does not run; it is not a separate background garbage collector. Check both
byte quota and inode quota before launch and audit exact inactive paths before
manual reclamation.

## Launch review

1. Validate frozen dataset/prompt/image hashes and required history artifacts.
2. Check cluster resource ratios in both controller and worker settings.
3. Test the actual repository setup path, not just model output schemas.
4. Confirm independent run paths, clean worktree, and no duplicate supervisor.
5. After launch confirm actual Slurm allocation and startup, then stop polling
   unless the user requests monitoring.
