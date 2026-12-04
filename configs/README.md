# Configuration Index

## Maintained entry points

| Binding | Use |
| --- | --- |
| [Live MultiLang 143](swe_live_multilang_143_pce_v1.yaml) | Current repair and acceptance binding. Worker submission defaults to false. |
| [Supervisor template](hpc_supervisor.example.yaml) | Fill in a new reviewed run identity and use the shared Supervisor. |
| [ULHPC example](ulhpc_submit.example.yaml) | Cluster connection options. Keep actual credentials in the established private environment. |
| [Planner](prompts/swe_verified_safe_pce_planner_v6_anchor_ablation_20260913.yaml) | The exact template referenced by the Live binding. |
| [Split Coder](prompts/safe_pce_code_split_v1.yaml) | The code/test patch submission contract referenced by Live. Only the code patch is passed to the official evaluator. |

The Live binding selects its case data with its own dataset, image and
selection manifests. Prompt references specify the corresponding role's text.
Read the [PCE contract](../docs/safe-pce.md) and
[HPC acceptance](../docs/hpc-submit.md) before choosing a run configuration.

## Frozen contracts and reproduction

Use the [formal-history index](../docs/history/README.md) to locate a dated
runtime, its source identity, and its original inputs. Formal YAMLs and
frozen prompts still referenced by a current loader or regression remain at
their existing paths. A move requires checking references and retaining the
original bytes with the historical source identity.

[Archived launch identities](archive/supervisor_launches/README.md) and
[other superseded configurations](archive/README.md) are kept separately.
