# Safe PCE Execution

The shared repository runner executes planning, independent coding and official
evaluation. It keeps reproducible artifact identities and separates the three
phase workspaces. Dataset adapters bind the case projection, base commit,
accepted image and evaluator. They use the existing Worker, Controller and
retry path.

Each run freezes its own dataset, case selection, prompt sources and image
receipts. Current bindings are listed in the [configuration index](../configs/README.md).
Older selection designs and results are in [formal run history](history/README.md).

## Phase And Artifact Boundary

Each Slurm array element owns one case:

```text
frozen task + verified base commit
  -> isolated Planner workspace -> bounded START_PLAN ... END_PLAN submission
  -> atomic Plan checkpoint + SHA-256 verification
  -> fresh isolated Code workspace(issue + exact Plan text)
  -> atomic patch checkpoint
  -> fresh official evaluator workspace(test patch + code patch)
  -> resolved | unresolved | unknown
```

The current `direct_human_markdown_v5` completion protocol is:

```text
START_PLAN
# Plan

<task-specific Markdown Plan>
END_PLAN
```

A project-local Agent adapter recognizes that terminal response before shell
parsing. Code fences, backticks, `$()` syntax, quotes, and template fragments
in the Plan therefore cannot be executed or reconstructed as shell. The Host
selects the exact bytes between the two boundary markers as Plan authority. It
does not repair, trim, or normalize those bytes. Provider text after
`END_PLAN` is excluded from the Plan but retained, with its hash, as raw audit
evidence. A missing or malformed boundary is rejected before checkpointing and
the ordinary bounded Slurm retry starts a fresh Planner. Legacy stdout/file
submission is rejected; no `/tmp` file can override the submitted Plan.

For current direct Safe PCE submissions, the Host validates but never repairs
the Plan. The artifact must start with `# Plan`, contain substantive
task-specific Markdown, and contain no known tool-protocol residue. It does not
require Navigation, Reproduction, Patch, or Validation headings. Those NRPV
requirements belong only to the frozen `direct_final_plan_v1` protocol.

The Host records the exact Plan text, hash, submission protocol, and raw
trajectory atomically. It verifies the hash before Code starts. Code receives
only the issue and that Plan string in a fresh base-commit workspace. Planner
workspace state, shell variables, environment changes, and temporary files do
not cross the boundary.

Code changes are collected from the isolated repository diff. The split Code
protocol retains the diagnostic test patch separately. Evaluation uses the
Code patch and the official test assets. Unscorable operational failures retain
their infrastructure disposition.

The Controller distinguishes case-local operational failures from run-level
integrity failures. A case-local failure with a complete identity-bound worker
record becomes an `incomplete` consolidated row and does not stop retries for
other cases. Shared-runtime failures, malformed outputs, and fingerprint or
instance mismatches still block the run. The original atomic worker failure is
retained inside the incomplete record and in its attempt evidence; the Host
does not repair it or assign a scientific outcome.

An empty Code submission is an Agent contract failure, not an evaluator
outcome. It is rejected before the Code checkpoint is written. The retained
Plan checkpoint is then reused while the bounded Slurm retry starts a fresh
Code Agent; exhausting those retries remains operationally incomplete rather
than becoming `unresolved`.

Retained artifact references are relative to the canonical run directory, not
to an `ulhpc-submit` staging copy. Consolidated rows include the Plan and Patch
SHA-256 values directly. Submission workdirs may therefore be reclaimed without
leaving the result authority dependent on their absolute paths.

## Agent Environment Boundary

Planner and Code use the dependencies already present in the SIF, trying
`/opt/miniconda3/envs/testbed/bin/python` first. Their Apptainer execution uses
`--containall`, disables the automatic host-current-directory mount, and binds
only the phase-local `/testbed`, HOME, and `/tmp` directories needed by the
Agent. The image's `/opt/miniconda3/pkgs` download/unpack cache is masked by an
empty read-only phase-local directory; the actual testbed environment remains
available. This boundary is based on path provenance, not a semantic guess
about which repository files are relevant: the complete current `/testbed`
repository remains visible.

Before either Agent starts, Safe PCE prepares or verifies one reusable Git
bundle keyed by the frozen SIF SHA-256, dataset base commit, and history-policy
version. The bundle selects a single ref at the base commit, so it contains the
base and its ancestor closure but no future branch, tag, reflog, or unreachable
object. Creation uses one pack thread and bounded pack-window memory; it does
not run whole-repository aggressive garbage collection. Each Plan and Code
workspace still begins as a fresh SIF-derived `/testbed` copy, preserving
image-provided ignored setup files, but its disposable `.git` metadata is
replaced from the verified bundle before reset and cleanliness checks. Thus the
two Agents remain isolated while history preparation is paid once and can be
reused across retries and run identities. The evaluator instead starts from a
fresh immutable-SIF copy and performs no reset or clean. Bundle installation
also detaches only stale nested `.git` files that point into the replaced
top-level `.git/modules` directory. Checked-out submodule source remains
visible, but unavailable submodule history cannot break top-level Git
verification or expose extra history. The official
SWE-bench Python image builder may leave HEAD at the
dataset base or at one direct child whose subject is `SWE-bench`; the latter
freezes tracked harness preparation performed during the image build. The Host
verifies this exact lineage, the frozen SIF identity, and the absence of dirty
tracked changes before evaluation. Preserving that prepared commit is necessary
for official test-output parsing and does not expose the Evaluator to Agent
workspace state.

If an evaluator-only defect is found after Plan and Code checkpoints have been
atomically frozen, `scripts/resume_swe_verified_pce_evaluator.py` creates a new
identity-bound repair tree under `evaluator_repairs/<repair-id>`. It copies and
re-identifies only validated Plan/Code checkpoint payloads, never edits the
source run, and submits only the Evaluate phase. The repair has its own semantic
fingerprint, task manifests, attempts, raw outcomes, and summary; cases without
both completed checkpoints are skipped rather than synthesized.

Safe PCE also applies an Agent-only source-acquisition policy at the shell
execution boundary. Tool network isolation is configured separately. The source
policy blocks remote Git
acquisition, pip downloads and ambiguous/remote installs, write-like HTTP
requests, and non-Prompt URLs that visibly identify common solution surfaces
such as GitHub pull requests, commits, diffs, raw files, and package archives.
Clear local installs such as `pip install -e . --no-deps` remain available.
Other read-only HTTP is allowed and marked for later review.

Prompt URLs are extracted mechanically from the frozen issue description. The
comparison is exact after normalizing scheme/host and removing URL fragments;
path and query remain part of the identity. A Prompt URL authorizes only a
read-only HTTP request, not Git or pip acquisition. Prompt URLs that themselves
point to a likely solution surface remain accessible but are marked for review.

Every classified command produces a separate `source_access.jsonl` event. A
blocked command returns status 126 to the Agent and is not executed. The Host
does not rewrite the command, Plan, patch, or outcome. Query values and raw
commands are omitted from this log; hashes retain stable audit identity. Future
consolidated rows also contain a compact summary over every attempt, including
decision, reason, client, phase, execution-status, URL, malformed-event, block,
and review counts, plus relative paths and hashes for the per-attempt logs.
Review can therefore filter cases by the summary before opening trajectories,
while the event logs remain the detailed authority.

This is an accidental-leakage reduction and post-filtering aid, not a security
sandbox. It applies to Plan and Code Agents, never the official evaluator. The
command segmentation uses the `bashlex` AST to identify commands
inside ordinary lists, unquoted-newline boundaries, compound statements,
subshells, and command substitutions. This closes the observed
`cd`-then-newline-then-`curl` miss. Policy v3 also unwraps the observed GNU
`timeout` prefix before classifying an inner Git, pip, curl, or wget command.
Runtime-generated commands remain an audit and post-filtering concern rather
than a syntactic command-splitting claim.

## Acceptance

Reuse the same execution path in the acceptance smoke and the reviewed launch.
Check actual worker restoration of base history, ordinary-user workspace copy,
Codex launch, the exact Plan passed to Code, and the official evaluator receipt.
See [HPC acceptance](hpc-submit.md), the [shared contracts](engineering-contracts.md),
and the [accepted compute-node smoke receipts](history/repository-pce-smoke-acceptance-20261204.md).
