# Formal Run History

Use this index for baseline selection, historical comparison, and reproduction.
Keep results and checkpoints bound to the source and inputs recorded by their
original run. The [artifact catalog](../../output/catalog.json) records paths
and links to the [earlier artifact catalog](artifact-catalog-20260909.json).
Private run evidence stays in its retained storage location.

| Run or family | Evidence and version authority |
| --- | --- |
| Repository PCE refactor, 2026-12-04 | [Four HPC smoke acceptances](repository-pce-smoke-acceptance-20261204.md) record the exercised phases and exact source revisions. The [catalog](../../output/catalog.json) locates the frozen inputs and terminal results. |
| RPG AR8 and clean GEPA20 | [Terminal comparison](ar8-gepa20-learning-comparison-20261120.md) links both frozen configs and exact HPC run IDs. [AR method](codex-pce-research.md) and [RPG data contract](swe-rpg-learning-data.md) record the scope and original assets. |
| Safe PCE learning | [Task-only ACE and GEPA](safe-pce-ace-gepa.md) records the opt-in learning methods, transport lineage, and links to their run bindings. |
| Pro v2 GEPA12 and Native GEPA8 | The [catalog](../../output/catalog.json) identifies the interrupted runs and the local validation summary. Read both terminal boundaries with the observed candidate scores. |
| Live MultiLang 143 | The original v7 deployment keeps its file hashes and frozen cohort. The [catalog](../../output/catalog.json) records the first-wave identity. Evaluate repair readiness with the [current HPC checks](../hpc-submit.md). |
| SWE-Verified Safe PCE | [Verified run history](swe-verified-safe-pce.md) records the scope, selections, accounting, and result boundaries. |
| PolyBench | [Final PCE cleaning](polybench-candidate77x2-pce-final-cleaning-20260929.md) and [PCCE findings](offline-pcce-stage-findings.md) preserve run and comparison boundaries. |
| Paired ACE and GEPA | [Paired method](paired-blocking-signal-learning.md), [formal15](ace-codex-formal15-blocking-signal-audit.md), and [formal24 observations](ace-codex-formal24-15it-bullet-trigger-audit.md). |
| SWE-chat Behavioral and Hybrid | [Behavioral findings](behavioral-gepa-initial-findings.md), [Hybrid method](swe-chat-hybrid-ace-gepa.md), and [implementation history](swe-chat-hybrid-implementation-status.md). |
| Earlier Online GEPA, PCT and PCC | Published source is reachable through Git. The repository state at 95807f9f581eb3b2fc25f2b60100e5cf2f91b9c1 preserves the original PCT-era paths. Consult the corresponding result catalog and run record. |

Formal-run configs may remain at their original paths for reproducibility or
regression coverage. Match a config to the actual run receipt before using it
as evidence. A copied or relocated config does not replace the version in the
original run. Files that never reached a formal run or served only temporary
development are available separately in the [archive](../archive/README.md).
