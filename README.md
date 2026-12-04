# Software Planning Guidance Research

This repository studies how planning guidance affects software-agent behavior
and implementation. Safe PCE records the Plan, independent Code submission,
and official evaluation for each task. Learning and review methods use those
records under their own evidence and split contracts.

## Start here

- [Current documentation](docs/README.md) lists the maintained operational paths.
- [Scripts](scripts/README.md) lists one entry point per current operation.
- [Configuration](configs/README.md) identifies current bindings and prompt sources.
- [Formal run history](docs/history/README.md) locates frozen source, inputs, and
  results for audits and reproduction.
- [Research decisions](project_issues.md) records method questions and constraints.

The current dataset work is SWE-bench Live MultiLang. The post-refactor HPC
smoke accepted one Live case, one standalone Pro v2 case, a two-round RPG
Autoresearch run, and one Native GEPA iteration from its dedicated source
branch. Use the same worker path for a reviewed larger run and apply the
acceptance checks to its selected cases and exact staged source.
[Smoke evidence](docs/history/repository-pce-smoke-acceptance-20261204.md)
[Launch and acceptance requirements](docs/hpc-submit.md)

## Local validation

Run Python in the mini-swe conda environment. This focused test set exercises
the reusable history, container, evaluator, and Pro v2 PCE contracts locally.

    conda run -n mini-swe pytest --no-cov -q \
      tests/test_environment/test_repository_history.py \
      tests/test_environment/test_apptainer_env.py \
      tests/test_swe_rpg_pce.py tests/test_swe_bench_pro_v2_pce.py

Model calls and HPC jobs require explicit authorization. A new experiment
needs frozen inputs, an approved run identity, a budget, and acceptance
criteria. [Engineering contracts](docs/engineering-contracts.md)
