"""Independent configuration for GEPA rule optimization."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from src.config import DockerConfig
from src.optimization.hpc.config import HPCConfig


@dataclass(frozen=True)
class ModelConfig:
    model: str
    api_base: str
    api_key_env: str
    temperature: float
    max_steps: int
    cost_limit: float
    timeout: int
    max_attempts: int = 1
    agent_timeout_seconds: int = 0
    thinking: str | None = None


@dataclass(frozen=True)
class SearchConfig:
    max_metric_calls: int
    projection_metric_calls: int
    reflection_minibatch_size: int
    seed: int
    parallel: int
    skip_perfect_score: bool = True
    min_proposals: int = 0
    max_iterations: int | None = None
    primary_metric: str = "accuracy"


@dataclass(frozen=True)
class OfflineSearchConfig(SearchConfig):
    """Offline-only search semantics layered over shared GEPA settings."""

    train_case_repetitions: int = 1
    ce_repetitions: int = 1


@dataclass(frozen=True)
class ContainerConfig:
    """Container runtime selection for GEPA (Docker or Apptainer)."""

    runtime: str = "docker"
    module: str = "tools/Apptainer"
    sif_cache_dir: Path = Path("/tmp/vibe-sif-cache")
    writable_tmpfs: bool = True


@dataclass(frozen=True)
class OfflineExecutionConfig:
    backend: str = "local"


@dataclass(frozen=True)
class TaskConfig:
    semantics: str = "historical_resolution"


@dataclass(frozen=True)
class BehavioralRepositoryConfig:
    backend: str = "temporal_git_proxy"
    repositories_root: Path = Path("/tmp/vibe-behavioral-mirrors")
    workspace_root: Path = Path("/tmp/vibe-behavioral-checkouts")


@dataclass(frozen=True)
class BehavioralHybridConfig:
    enabled: bool = False
    learning_mode: str = "independent"
    max_items: int = 10
    shared_guide_words: int = 200
    condition_words: int = 40
    item_guide_words: int = 80
    shared_guide_tokens: int | None = None
    condition_tokens: int | None = None
    item_guide_tokens: int | None = None
    prompt_bundle: str = ""
    prompt_bundle_sha256: str = ""
    evidence_sif_cache_dir: str = ""
    evidence_image: str = "python:3.12-slim"
    evidence_sif_sha256: str = ""
    reflector_model: dict[str, Any] = field(default_factory=dict)
    curator_model: dict[str, Any] = field(default_factory=dict)
    refiner_enabled: bool = False
    refiner_model: dict[str, Any] = field(default_factory=dict)
    checker_model: dict[str, Any] = field(default_factory=dict)
    repository_history_cache_dir: str = ""
    dataset_file_sha256: dict[str, str] = field(default_factory=dict)
    shared_guide_enabled: bool = True


@dataclass(frozen=True)
class OptimizationConfig:
    dataset_snapshot: Path
    initial_rules_path: Path
    run_dir: Path
    checker: ModelConfig
    reflection: ModelConfig
    search: OfflineSearchConfig
    docker: DockerConfig
    container: ContainerConfig
    checker_prompt: str
    checker_instance_template: str
    reflection_prompt: str
    reflection_instance_template: str
    execution: OfflineExecutionConfig = field(
        default_factory=OfflineExecutionConfig
    )
    hpc: HPCConfig = field(default_factory=HPCConfig)
    task: TaskConfig = field(default_factory=TaskConfig)
    behavioral_repository: BehavioralRepositoryConfig = field(
        default_factory=BehavioralRepositoryConfig
    )
    hybrid: BehavioralHybridConfig = field(default_factory=BehavioralHybridConfig)
    # Safe PCE owns its Planner, Coder, evaluator and worker resource settings.
    # A reference avoids duplicating those settings in the learning controller.
    safe_pce_config: Path | None = None


def _mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping")
    return value


def _model(data: dict[str, Any], *, checker: bool) -> ModelConfig:
    thinking = data.get("thinking")
    if thinking not in (None, "enabled", "disabled"):
        raise ValueError("model thinking must be enabled, disabled, or omitted")
    temperature = float(data.get("temperature", 0.0 if checker else 0.7))
    if checker and temperature != 0.0:
        raise ValueError("checker.temperature must be exactly 0.0")
    max_attempts = int(data.get("max_attempts", 1))
    if max_attempts < 1:
        raise ValueError("model max_attempts must be positive")
    agent_timeout_seconds = int(data.get("agent_timeout_seconds", 0))
    if agent_timeout_seconds < 0:
        raise ValueError("model agent_timeout_seconds must be non-negative")
    return ModelConfig(
        model=str(data["model"]),
        api_base=str(data["api_base"]),
        api_key_env=str(data.get("api_key_env", "DEEPSEEK_API_KEY")),
        temperature=temperature,
        max_steps=int(data.get("max_steps", 50)),
        cost_limit=float(data.get("cost_limit", 1.0)),
        timeout=int(data.get("timeout", 1800)),
        max_attempts=max_attempts,
        agent_timeout_seconds=agent_timeout_seconds,
        thinking=thinking,
    )


def load_optimization_config(
    path: str | Path,
    *,
    require_api_keys: bool = True,
) -> OptimizationConfig:
    config_path = Path(path).resolve()
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    root = config_path.parents[1] if config_path.parent.name == "configs" else Path.cwd()
    pce_learning = raw.get("task", {}).get("semantics") == "safe_pce_resolution_v1"
    if pce_learning and "checker" in raw:
        raise ValueError("Safe PCE does not use checker settings; Planner/Coder settings belong in paths.safe_pce_config")
    # Retain the shared dataclass's legacy field, but never instantiate a
    # Checker in PCE mode. Its configuration is neither required nor consumed.
    checker_data = raw.get("checker", raw.get("reflection") if pce_learning else None)
    checker = _model(_mapping(checker_data, "checker"), checker=not pce_learning)
    reflection = _model(
        _mapping(raw.get("reflection"), "reflection"),
        checker=False,
    )
    search_data = _mapping(raw.get("search"), "search")
    docker_data = _mapping(raw.get("docker", {}), "docker")
    container_data = _mapping(raw.get("container", {}), "container")
    execution_data = _mapping(raw.get("execution", {}), "execution")
    task_data = _mapping(raw.get("task", {}), "task")
    repository_data = _mapping(
        raw.get("behavioral_repository", {}), "behavioral_repository"
    )
    hybrid_data = _mapping(raw.get("hybrid", {}), "hybrid")
    unknown = set(hybrid_data) - set(BehavioralHybridConfig.__dataclass_fields__)
    if unknown:
        raise ValueError(f"unknown hybrid fields: {sorted(unknown)}")
    hybrid = BehavioralHybridConfig(**hybrid_data)
    if type(hybrid.enabled) is not bool:
        raise ValueError("hybrid.enabled must be a boolean")
    if hybrid.enabled:
        if hybrid.learning_mode not in {"independent", "codex_subagents", "codex_reflection"}:
            raise ValueError("hybrid.learning_mode must be independent, codex_subagents or codex_reflection")
        if hybrid.learning_mode in {"codex_subagents", "codex_reflection"} and hybrid.curator_model.get("executor") != "codex_cli":
            raise ValueError(f"{hybrid.learning_mode} requires a Native Codex Curator")
        if hybrid.learning_mode == "codex_reflection" and (not pce_learning or hybrid.refiner_enabled):
            raise ValueError("codex_reflection requires Safe PCE semantics and refiner_enabled: false; "
                             "complete candidates use the existing validation/retry contract")
        from src.optimization.behavioral_hybrid import HybridLimits
        HybridLimits(hybrid.max_items, hybrid.shared_guide_words,
                     hybrid.condition_words, hybrid.item_guide_words,
                     hybrid.shared_guide_tokens, hybrid.condition_tokens, hybrid.item_guide_tokens,
                     shared_guide_enabled=hybrid.shared_guide_enabled)
        if not hybrid.prompt_bundle or not hybrid.evidence_sif_cache_dir:
            raise ValueError("hybrid requires prompt_bundle and evidence_sif_cache_dir")
        if type(hybrid.refiner_enabled) is not bool:
            raise ValueError("hybrid.refiner_enabled must be boolean")
        for role_model in (hybrid.reflector_model, hybrid.curator_model, hybrid.refiner_model, hybrid.checker_model):
            if not isinstance(role_model, dict):
                raise ValueError("hybrid role models must be mappings")
            if set(role_model) & {"api_key", "token", "password"}:
                raise ValueError("hybrid models must reference private credentials, not include their values")
    hpc_data = _mapping(raw.get("hpc", {}), "hpc")
    prompts = _mapping(raw.get("prompts", {} if pce_learning else None), "prompts")
    paths = _mapping(raw.get("paths"), "paths")

    if require_api_keys:
        key_models = [checker, reflection]
        if hybrid.enabled:
            key_models = []
            if not pce_learning and hybrid.checker_model.get("executor") != "codex_cli":
                key_models.append(checker)
            roles = ("curator",) if hybrid.learning_mode == "codex_reflection" else ("reflector", "curator", "refiner")
            for role in roles:
                if role == "refiner" and not hybrid.refiner_enabled:
                    continue
                override = getattr(hybrid, f"{role}_model")
                if override.get("executor") != "codex_cli":
                    key_models.append(replace(reflection, api_key_env=override.get("api_key_env", reflection.api_key_env)))
        for model_config in key_models:
            if not os.environ.get(model_config.api_key_env):
                raise ValueError(
                    f"environment variable {model_config.api_key_env} is not set"
                )

    search = OfflineSearchConfig(
        max_metric_calls=int(search_data["max_metric_calls"]),
        projection_metric_calls=int(
            search_data.get(
                "projection_metric_calls",
                search_data["max_metric_calls"],
            )
        ),
        reflection_minibatch_size=int(
            search_data.get("reflection_minibatch_size", 3)
        ),
        seed=int(search_data.get("seed", 42)),
        parallel=int(search_data.get("parallel", 1)),
        skip_perfect_score=bool(search_data.get("skip_perfect_score", True)),
        min_proposals=int(search_data.get("min_proposals", 0)),
        max_iterations=(
            int(search_data["max_iterations"])
            if search_data.get("max_iterations") is not None
            else None
        ),
        primary_metric=str(search_data.get("primary_metric", "resolved_rate" if pce_learning else "accuracy")),
        train_case_repetitions=int(
            search_data.get("train_case_repetitions", 1)
        ),
        ce_repetitions=search_data.get("ce_repetitions", 1),
    )
    if type(search.ce_repetitions) is not int or search.ce_repetitions < 1:
        raise ValueError("search.ce_repetitions must be a positive integer")
    if search.ce_repetitions > 1 and (not pce_learning or search.train_case_repetitions != 1):
        raise ValueError("search.ce_repetitions requires Safe PCE and train_case_repetitions=1")
    if min(
        search.max_metric_calls,
        search.projection_metric_calls,
        search.reflection_minibatch_size,
        search.parallel,
        search.train_case_repetitions,
    ) < 1:
        raise ValueError("search budgets and parallelism must be positive")
    if search.min_proposals < 0:
        raise ValueError("search.min_proposals must be non-negative")
    if search.max_iterations is not None and search.max_iterations < 1:
        raise ValueError("search.max_iterations must be positive when set")
    if search.primary_metric not in (("resolved_rate",) if pce_learning else ("accuracy", "balanced_accuracy")):
        raise ValueError(
            "search.primary_metric must be resolved_rate for Safe PCE, otherwise accuracy or balanced_accuracy"
        )
    if search.primary_metric == "balanced_accuracy" and search.skip_perfect_score:
        raise ValueError(
            "search.skip_perfect_score must be false when primary_metric is "
            "balanced_accuracy because class-weighted examples do not share "
            "one perfect score"
        )

    docker = DockerConfig(
        workdir=str(docker_data.get("workdir", "/testbed")),
        timeout=int(docker_data.get("timeout", 30)),
        delete_images_after_instance=bool(
            docker_data.get("delete_images_after_instance", True)
        ),
        min_free_gb=int(docker_data.get("min_free_gb", 20)),
        max_cached_images=int(docker_data.get("max_cached_images", 75)),
        polybench_build_fallback=False,
    )

    def resolve(raw_path: str) -> Path:
        raw_path = os.path.expandvars(raw_path)
        candidate = Path(raw_path)
        return candidate if candidate.is_absolute() else root / candidate

    container = ContainerConfig(
        runtime=str(container_data.get("runtime", "docker")),
        module=str(container_data.get("module", "tools/Apptainer")),
        sif_cache_dir=resolve(str(container_data.get("sif_cache_dir", "/tmp/vibe-sif-cache"))),
        writable_tmpfs=bool(container_data.get("writable_tmpfs", True)),
    )
    if container.runtime not in ("docker", "apptainer", "none"):
        raise ValueError(
            "container.runtime must be 'docker', 'apptainer', or 'none', "
            f"got {container.runtime!r}"
        )
    execution = OfflineExecutionConfig(
        backend=str(execution_data.get("backend", "local")),
    )
    if execution.backend not in ("local", "hpc_slurm"):
        raise ValueError(
            "execution.backend must be 'local' or 'hpc_slurm'"
        )
    task = TaskConfig(
        semantics=str(task_data.get("semantics", "historical_resolution"))
    )
    if task.semantics not in (
        "historical_resolution",
        "behavioral_plan_acceptability_v1",
        "safe_pce_resolution_v1",
    ):
        raise ValueError(f"unsupported task.semantics: {task.semantics!r}")
    behavioral_repository = BehavioralRepositoryConfig(
        backend=str(repository_data.get("backend", "temporal_git_proxy")),
        repositories_root=resolve(
            str(
                repository_data.get("repositories_root", "/tmp/vibe-behavioral-mirrors")
            )
        ),
        workspace_root=resolve(
            str(repository_data.get("workspace_root", "/tmp/vibe-behavioral-checkouts"))
        ),
    )
    if behavioral_repository.backend != "temporal_git_proxy":
        raise ValueError("behavioral_repository.backend must be 'temporal_git_proxy'")
    if hybrid.enabled:
        import hashlib
        if task.semantics not in {"behavioral_plan_acceptability_v1", "safe_pce_resolution_v1"}:
            raise ValueError("hybrid requires Behavioral acceptability or Safe PCE semantics")
        bundle_path = resolve(hybrid.prompt_bundle)
        bundle_bytes = bundle_path.read_bytes()
        hybrid = replace(hybrid, prompt_bundle=str(bundle_path),
                         prompt_bundle_sha256=hashlib.sha256(bundle_bytes).hexdigest(),
                         evidence_sif_cache_dir=str(resolve(hybrid.evidence_sif_cache_dir)))
        hybrid_prompts = _mapping(yaml.safe_load(bundle_bytes), "hybrid prompts")
        prompt_keys = (("reflection_task",) if hybrid.learning_mode == "codex_reflection" else
                       (("reflector_task", "curator_task", "refiner_task") if pce_learning else
                        ("checker_task", "checker_instance", "reflector_task", "curator_task")))
        for key in prompt_keys:
            if not isinstance(hybrid_prompts.get(key), str) or not hybrid_prompts[key].strip():
                raise ValueError(f"hybrid prompt {key} must be nonempty")
        if not pce_learning:
            prompts = dict(prompts, checker_system=hybrid_prompts["checker_task"],
                           checker_instance=hybrid_prompts["checker_instance"])
    if pce_learning and (not hybrid.enabled or not paths.get("safe_pce_config")):
        raise ValueError("Safe PCE learning requires hybrid.enabled and paths.safe_pce_config")
    if pce_learning and hybrid.shared_guide_enabled:
        raise ValueError("Safe PCE rules learning requires hybrid.shared_guide_enabled: false")
    hpc_defaults = HPCConfig()
    try:
        default_worker_config_path = str(config_path.relative_to(root))
    except ValueError:
        default_worker_config_path = str(config_path)
    retired_offline_hpc_fields = {
        "max_running_array_tasks",
        "array_concurrency",
    } & set(hpc_data)
    if retired_offline_hpc_fields:
        fields = ", ".join(sorted(retired_offline_hpc_fields))
        raise ValueError(
            "Offline HPC no longer accepts project-level Slurm concurrency "
            f"limits ({fields}); submit every Agent task and let Slurm schedule"
        )
    if execution.backend == "hpc_slurm" and search.parallel != 1:
        raise ValueError(
            "Offline HPC requires search.parallel=1 because Agent-task "
            "concurrency belongs to Slurm, not the GEPA controller"
        )
    if (
        execution.backend == "local"
        and checker.agent_timeout_seconds
        and search.parallel != 1
    ):
        raise ValueError(
            "Offline local execution with checker.agent_timeout_seconds "
            "requires search.parallel=1; the soft deadline interrupts one "
            "main-thread Agent session"
        )
    hpc = HPCConfig(
        submit=bool(hpc_data.get("submit", hpc_defaults.submit)),
        remote_project_dir=str(
            hpc_data.get("remote_project_dir", hpc_defaults.remote_project_dir)
        ),
        remote_task_dir=str(
            hpc_data.get("remote_task_dir", hpc_defaults.remote_task_dir)
        ),
        remote_env_file=str(
            hpc_data.get("remote_env_file", hpc_defaults.remote_env_file)
        ),
        ulhpc_config=str(
            hpc_data.get("ulhpc_config", hpc_defaults.ulhpc_config)
        ),
        partition=str(hpc_data.get("partition", hpc_defaults.partition)),
        cpus_per_task=int(
            hpc_data.get("cpus_per_task", hpc_defaults.cpus_per_task)
        ),
        mem=str(hpc_data.get("mem", hpc_defaults.mem)),
        time=str(hpc_data.get("time", hpc_defaults.time)),
        # This loader forbids project-level concurrency limits above. Do not
        # inherit the shared legacy default and silently throttle Agent waves.
        max_running_array_tasks=0,
        poll_interval_seconds=int(
            hpc_data.get(
                "poll_interval_seconds",
                hpc_defaults.poll_interval_seconds,
            )
        ),
        task_output_grace_seconds=int(
            hpc_data.get(
                "task_output_grace_seconds",
                hpc_defaults.task_output_grace_seconds,
            )
        ),
        missing_task_grace_seconds=int(
            hpc_data.get(
                "missing_task_grace_seconds",
                hpc_defaults.missing_task_grace_seconds,
            )
        ),
        max_task_attempts=int(
            hpc_data.get("max_task_attempts", hpc_defaults.max_task_attempts)
        ),
        python_module=str(
            hpc_data.get("python_module", hpc_defaults.python_module)
        ),
        container_module=str(
            hpc_data.get("container_module", hpc_defaults.container_module)
        ),
        python_bin=str(hpc_data.get("python_bin", hpc_defaults.python_bin)),
        job_name_prefix=str(
            hpc_data.get("job_name_prefix", hpc_defaults.job_name_prefix)
        ),
        worker_config_path=str(
            hpc_data.get("worker_config_path", default_worker_config_path)
        ),
    )
    if min(
        hpc.cpus_per_task,
        hpc.poll_interval_seconds,
        hpc.task_output_grace_seconds,
        hpc.missing_task_grace_seconds,
        hpc.max_task_attempts,
    ) < 1:
        raise ValueError("hpc numeric resources and retry settings must be positive")
    if task.semantics == "historical_resolution" and container.runtime == "none":
        raise ValueError("historical Offline execution requires a container runtime")
    if (
        execution.backend == "hpc_slurm"
        and task.semantics == "historical_resolution"
        and container.runtime != "apptainer"
    ):
        raise ValueError(
            "Offline HPC Slurm execution requires container.runtime: apptainer"
        )
    if (
        task.semantics in {"behavioral_plan_acceptability_v1", "safe_pce_resolution_v1"}
        and container.runtime != "none"
    ):
        raise ValueError("the learning controller requires container.runtime: none; Agent isolation is role-owned")

    initial_guideline = paths.get("initial_guideline", paths.get("initial_rules"))
    if initial_guideline is None:
        raise ValueError("paths.initial_guideline is required")

    return OptimizationConfig(
        dataset_snapshot=resolve(str(paths["dataset_snapshot"])),
        # Internal attribute retained for compatibility with shared Online and
        # historical Offline plumbing; new Offline configs call this artifact
        # a guideline.
        initial_rules_path=resolve(str(initial_guideline)),
        run_dir=resolve(str(paths["run_dir"])),
        checker=checker,
        reflection=reflection,
        search=search,
        docker=docker,
        container=container,
        checker_prompt="" if pce_learning else str(prompts["checker_system"]),
        checker_instance_template="" if pce_learning else str(prompts["checker_instance"]),
        reflection_prompt="" if pce_learning else str(prompts["reflection_system"]),
        reflection_instance_template="" if pce_learning else str(prompts["reflection_instance"]),
        execution=execution,
        hpc=hpc,
        task=task,
        behavioral_repository=behavioral_repository,
        hybrid=hybrid,
        safe_pce_config=resolve(str(paths["safe_pce_config"])) if pce_learning else None,
    )
