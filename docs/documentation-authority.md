# Documentation Authority And Lifecycle

This document defines where durable project knowledge belongs. Markdown files
are not the authority for a live experiment's current iteration, queue state,
latest candidate, or estimated completion time.

## Responsibility By Artifact

| Artifact | Stores | Must not store |
|---|---|---|
| `README.md` | Project purpose, frozen headline results, and entry points | Live run progress or provisional candidate rankings |
| `docs/README.md` | Documentation map and archive boundary | Method details or status summaries |
| Method documents under `docs/` | Stable method contracts, evidence boundaries, scoring, retry/resume semantics, and reproducibility-relevant development findings | Queue state, iteration counters, ETAs, or “prepared/running” status |
| Dataset documents | Cleaning policy, frozen manifests and counts, provenance, and known limitations | In-progress audit notes |
| Operating references under `docs/knowledge/` | Reusable requirements and measured lessons that inform a maintained path | Default launch instructions for a dated run |
| `docs/history/` and `output/catalog.json` | Formal run evidence, exact source and input identities, and selected acceptance records | Current launch authority |
| `project_issues.md` | Unresolved methodological decisions, accepted constraints, and deferred risks | Operational task lists or run-progress tracking |
| Frozen configs and manifests | Run identity, inputs, split, fingerprints, budget, stopping rule, resources, and incomplete policy | Scientific interpretation of results |
| Runtime artifacts | Live and terminal execution state | General method documentation |
| `docs/reference/` | Stable third-party or provenance references | Current project behavior |
| Archive trees | Superseded material retained for audit or reproduction | Current authority |

Supervisor launch YAMLs are operational identities, not workflow
implementations. Keep only the next reviewed launch identity beside current
configs. Move terminal, superseded, or paused identities to
`configs/archive/supervisor_launches/`; do not duplicate their transient queue
or progress state in documentation.

## Runtime Authority

For an active or recently completed run, inspect runtime artifacts rather than
Markdown. Depending on the workflow, these include `controller_status.json`,
`progress.json` or `iteration_progress.json`, per-wave `task_state.json`, Agent
artifacts, and Slurm `squeue`/`sacct` state. Repository documentation may name
these authorities and explain their semantics, but must not mirror their latest
values.

Avoid status phrases such as “currently running”, “ready but not launched”,
“iteration 19/30”, “best candidate so far”, or an ETA in durable method docs.
A completed run may be documented only after its terminal authority is checked,
and only when the result or failure changes scientific interpretation, method
design, or reproducibility requirements.

## Promotion Rules

Before adding information to durable documentation, ask whether it remains
useful after the current run and whether an authoritative artifact supports it.

- Place terminal results with their formal run in `docs/history/`. Promote an
  enduring implementation lesson to the relevant current method or operating
  reference. Record the frozen identity and interpretation boundary.
- Promote a design decision to the relevant method document when it changes
  evidence flow, scoring, execution semantics, or reproducibility.
- Record an unresolved methodological choice or known deferred risk in
  `project_issues.md`, and remove it when resolved.
- Keep transient progress, queue incidents that do not change the method, and
  provisional candidate observations in runtime artifacts or the conversation.
- Move superseded explanations to an archive only when audit value justifies
  retaining them; do not make readers reconstruct current behavior from it.

Prefer links to the single owning document over duplicated summaries. Frozen
headline results may appear briefly in `README.md`, but their detailed evidence
and limitations belong in one knowledge or method document.

## Maintained Repository Surface

Keep an entry in ordinary navigation when a maintained operation uses it.
Give it one owning document, a verified source baseline and a clear purpose.
Current repairs may be listed with their acceptance status. A completed formal
run belongs in the run index with its exact source, configurations and results.
Put superseded drafts and narrow obsolete experiments in the archive.
Shared components stay in place while a current flow or retained regression
requires them. A dependency may stay at its working path without appearing as
an operational entry.

For one recurring operational goal, maintain one entry point and supply run
differences as configuration. Archive completed date-specific wrappers rather
than leaving them beside reusable tools. A missing static reference alone does
not make a command-line tool obsolete; record its purpose in the owning index.

Before moving code or configs, check the retained runtime and test references,
including worker module strings, shell paths, and transitive YAML inputs.
Preserve frozen bytes and recorded path identities. Reproduce historical
launches from their original source revision and effective configuration.
Verify that cleanup preserves the active cases, prompts and execution identities.

Private helpers, diagnostics and source snapshots belong under ignored
`.local/` directories. Before pruning stale worktree metadata, preserve its
commit identities and move surviving unique files/results into a private
recovery archive. Archive and cleanup are not permission to discard research
evidence or unrelated uncommitted work.
