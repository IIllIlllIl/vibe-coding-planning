# Documentation Index

Start with the current task's owner. Consult formal history for baseline
selection, result interpretation, or reproduction. Open the separate archive
when a task calls for the superseded draft, smoke, or troubleshooting record.

## Current authority

| Document | Responsibility |
| --- | --- |
| [Repository scope](branch-scope.md) | Maintained paths, opt-in workflows, and evidence boundaries |
| [Documentation lifecycle](documentation-authority.md) | What belongs in the current, formal-history, and archive paths |
| [Safe PCE](safe-pce.md) | Planner, Coder, official evaluation, and scientific receipts |
| [HPC operations](hpc-submit.md) | Acceptance, submission, resources, credentials, and recovery |
| [Engineering contracts](engineering-contracts.md) | Shared execution, isolation, checkpoints, and failure handling |
| [Scripts](../scripts/README.md) | Maintained operational entry points |
| [Configuration](../configs/README.md) | Current bindings and their source dependencies |
| [Research decisions](../project_issues.md) | Open scientific decisions and reviewed constraints |

## Operating references

Read these when the corresponding subsystem changes.

- [Retries and checkpoints](knowledge/checkpoint-and-retry.md)
- [Agent isolation and artifacts](knowledge/isolation-and-artifacts.md)
- [Blocking-policy acceptance](knowledge/blocking-policy-acceptance-20261028.md)
- [Agent budgets](knowledge/agent-budgeting.md) and [HPC memory](knowledge/hpc-memory-accounting-20261013.md)
- [Cleanup lifecycle](knowledge/cleanup-lifecycle.md) and [result retention](knowledge/hpc-result-retention.md)

## Historical material

[Formal runs and their original versions](history/README.md) are the reference
for **what was executed and what it established**, including the
[post-refactor HPC smoke evidence](history/repository-pce-smoke-acceptance-20261204.md).
[Archives](archive/README.md)
retain superseded development material. The [artifact index](../output/README.md)
locates run directories while job status and checkpoint files own live progress.
