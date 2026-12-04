# Maintained Research and Engineering Scope

## Current execution

The maintained operational path is repository Safe PCE, using the shared
Planner, independent Coder, official evaluator, and Slurm lifecycle. Verified,
RPG, Pro v2 and Live bindings share this path through their own case and
evaluator definitions. The current Live MultiLang binding is in repair and
acceptance. [Safe PCE contract](safe-pce.md) [Operational entries](../scripts/README.md)

Keep shared Agent isolation, image verification, base history, storage,
checkpoints and evidence handling in the main code tree. Source required by an
active import, CLI, runtime configuration, or retained regression stays at its
working path until the dependency is removed and verified.

## Research and reproduction

AR, GEPA, checklist ACE, paired blocking signals, PCCE and fixed-Plan
evaluation are explicitly selected workflows. Their reusable components and
regressions may remain present. For a new use, confirm the method, its inputs,
and the closest successful formal baseline. [Formal run history](history/README.md)

Frozen source revisions, selections, effective prompts, image receipts and
runtime artifacts define the original experiment. Keep those bindings in the
original run record when changing main-directory navigation. A prior acceptance
run establishes the exercised behavior on its own source and inputs.

## Evidence boundary

Planner and Coder receive the task and approved repository view. Code also
receives the exact accepted Plan. Official test and reference assets stay with
the evaluator. Retrospective supervision follows the selected learning
method's visibility rules. SWE-chat human acceptance is a historical decision
proxy. Paired learning uses within-task outcomes and task-only PCE uses official
evaluator evidence. Keep these interpretations with their original designs.

Operational progress comes from Slurm and persisted run state. Historical
discussion belongs with its run evidence, and superseded preparation notes
belong in the separate [archive](archive/README.md).
