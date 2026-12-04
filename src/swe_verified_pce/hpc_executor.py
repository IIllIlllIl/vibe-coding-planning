"""Independent Slurm transport for frozen SWE-Verified PCE regeneration."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import shlex
from typing import Any, Sequence

from src.optimization.hpc.task_batch import (
    SlurmTaskBatch,
    TaskAttemptsExhausted,
    TaskFiles,
    atomic_json,
    read_json,
)
from src.environment.source_access import summarize_source_access_logs
from src.optimization.audit import optional_diagnostic
from src.swe_verified_pce.config import SWEVerifiedPCEConfig
from src.swe_verified_pce.dataset import file_sha256
from src.swe_verified_pce.models import SWEVerifiedPCECase
from src.swe_verified_pce.evaluator import _terminal
from src.swe_verified_pce.runner import SWEVerifiedPCERunner, checkpoint_identity, phase_checkpoint, code_rejections
from src.agents.runtime import credential_envs
from src.agents.output_contract import AgentOutputContractError


def _credential_envs(config):
    return credential_envs(getattr(config, "agent_backends", {}).get(role, asdict(getattr(config, role)))
                           for role in ("plan", "code"))


def _stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
    ).hexdigest()


def _package_identity(import_name: str, distribution_name: str) -> dict[str, str]:
    spec = importlib.util.find_spec(import_name)
    if spec is None or not spec.submodule_search_locations:
        raise RuntimeError(f"required package is unavailable: {import_name}")
    root = Path(next(iter(spec.submodule_search_locations)))
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(str(path.relative_to(root)).encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return {
        "version": importlib.metadata.version(distribution_name),
        "python_source_sha256": digest.hexdigest(),
    }


def pce_semantic_sha256(
    config: SWEVerifiedPCEConfig,
    *,
    additional_sources: Sequence[Path] = (),
    third_party_identity: dict[str, Any] | None = None,
    include_swebench: bool = True,
) -> str:
    root = Path(__file__).resolve().parents[2]
    sources = [
        root / "src" / "artifact_policy.py",
        root / "src" / "agents" / "_deps.py",
        root / "src" / "agents" / "plan_agent.py",
        root / "src" / "agents" / "plan_submission.py",
        root / "src" / "agents" / "planning_artifact.py",
        root / "src" / "agents" / "code_agent.py",
        root / "src" / "agents" / "pce_backend.py",
        root / "src" / "agents" / "codex_hooks.py",
        root / "src" / "agents" / "runtime.py",
        root / "src" / "agents" / "output_contract.py",
        root / "src" / "exceptions.py",
        root / "src" / "pce_dataset.py",
        root / "src" / "optimization" / "hpc" / "slurm.py",
        root / "src" / "optimization" / "hpc" / "task_batch.py",
        root / "src" / "optimization" / "audit.py",
        root / "src" / "optimization" / "online_models.py",
        *([root / "src" / "optimization" / name for name in
           ("codex_cli_runtime.py", "codex_private_mount.py")]
          if getattr(config, "agent_backends", {}) else []),
        root / "src" / "environment" / "apptainer_env.py",
        root / "src" / "environment" / "repository_baseline.py",
        root / "src" / "environment" / "repository_history.py",
        root / "src" / "environment" / "source_access.py",
        *sorted((root / "src" / "swe_verified_pce").glob("*.py")),
        *additional_sources,
    ]
    return _stable_hash(
        {
            "schema": 2,
            **({"workspace_preparation": config.workspace_preparation}
               if getattr(config, "workspace_preparation", "inline") != "inline" else {}),
            **({"node_local_workspaces": True} if getattr(config, "node_local_workspaces", False) else {}),
            **({"pce_window_size": config.pce_window_size} if getattr(config, "pce_window_size", 0) else {}),
            "source": {
                str(path.relative_to(root)): file_sha256(path) for path in sources
            },
            "plan": asdict(config.plan),
            **({"agent_network_disabled": True} if getattr(config, "agent_network_disabled", False) else {}),
            **({"planning_rules": config.planning_rules} if getattr(config, "planning_rules", "") else {}),
            "code": asdict(config.code),
            "code_submission_protocol": config.code_submission_protocol,
            **({"agent_backends": config.agent_backends} if getattr(config, "agent_backends", {}) else {}),
            "docker": asdict(config.docker),
            "container": {
                **asdict(config.container),
                "sif_cache_dir": str(config.container.sif_cache_dir),
            },
            "slurm_evaluator_timeout_outcome": (config.slurm_evaluator_timeout_outcome),
            "plan_submission_protocol": config.plan_submission_protocol,
            "pce_runs_per_instance": config.pce_runs_per_instance,
            "execution_manifest_sha256": (
                file_sha256(config.execution_manifest)
                if config.execution_manifest is not None
                else None
            ),
            "prompts": {
                "plan_system": config.plan_prompt,
                "plan_instance": config.plan_instance_template,
                "code_system": config.code_prompt,
                "code_instance": config.code_instance_template,
                "nrpv": config.nrpv_block,
            },
            "attempts": config.hpc.max_task_attempts,
            "third_party": {
                "mini_swe_agent": _package_identity("minisweagent", "mini-swe-agent"),
                **({"swebench": _package_identity("swebench", "swebench")} if include_swebench else {}),
                **(third_party_identity or {}),
            },
        }
    )


def execution_fingerprint(
    config: SWEVerifiedPCEConfig,
    cases: Sequence[SWEVerifiedPCECase],
    *,
    semantic_sha256: str | None = None,
) -> str:
    return _stable_hash(
        {
            "schema": 1,
            "semantic_sha256": semantic_sha256 or pce_semantic_sha256(config),
            "dataset_manifest_sha256": file_sha256(
                config.dataset_snapshot / "manifest.json"
            ),
            "image_manifest_sha256": file_sha256(config.image_manifest),
            "selection_manifest_sha256": (
                file_sha256(config.selection_manifest)
                if config.selection_manifest is not None
                else None
            ),
            "cases": [
                {
                    "instance_id": case.instance_id,
                    "row_sha256": case.row_sha256,
                    "image_ref": case.image.requested_ref,
                    "sif_sha256": case.image.sif_sha256,
                }
                for case in cases
            ],
        }
    )


def recover_exhausted_evaluator_timeout(
    *,
    batch_dir: Path,
    task: TaskFiles,
    fingerprint: str,
    max_attempts: int,
    case_from_dict: Any = SWEVerifiedPCECase.from_dict,
    runner_class: Any = SWEVerifiedPCERunner,
) -> dict[str, Any] | None:
    """Legacy PCCE terminal reporting; current PCE retries evaluation instead."""

    if max_attempts != 3:
        raise ValueError("evaluator Slurm-timeout recovery requires three attempts")

    manifest = json.loads(task.manifest_path.read_text(encoding="utf-8"))
    case_value = dict(manifest["case"])
    source_value = dict(case_value.get("source", case_value))
    case = case_from_dict(source_value)
    identity = checkpoint_identity(case, execution_fingerprint=fingerprint)
    checkpoint_dir = batch_dir / "checkpoints" / f"task_{task.index:04d}"

    def checkpoint(phase: str) -> dict[str, Any] | None:
        path = checkpoint_dir / f"{phase}.json"
        if not path.is_file():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("checkpoint_identity") != identity or value.get("phase") != phase:
            raise ValueError("evaluator-timeout checkpoint identity mismatch")
        payload = value.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("evaluator-timeout checkpoint payload is invalid")
        return payload

    plan = checkpoint("plan")
    code = checkpoint("code")
    if plan is None or code is None or checkpoint("evaluate") is not None:
        return None
    marker_path = checkpoint_dir / "evaluate_started.json"
    if not marker_path.is_file():
        return None
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    if (
        marker.get("checkpoint_identity") != identity
        or marker.get("phase") != "evaluate"
    ):
        raise ValueError("evaluator-start marker identity mismatch")
    attempts = []
    for attempt in range(1, max_attempts + 1):
        status_path = task.attempts_dir / f"attempt_{attempt:02d}" / "slurm_status.json"
        if not status_path.is_file():
            return None
        status = json.loads(status_path.read_text(encoding="utf-8"))
        if (
            status.get("state") != "TIMEOUT"
            or status.get("instance_id") != task.instance_id
            or status.get("task_index") != task.index
        ):
            return None
        attempts.append(status)
    evaluator_result = _terminal(
        outcome="unknown",
        reason="slurm_evaluator_timeout_after_attempts",
        evaluator_resolved=None,
        evidence={
            "evaluator_attempts_exhausted": max_attempts,
            "slurm_attempts": attempts,
        },
    )
    atomic_json(
        checkpoint_dir / "evaluate.json",
        {
            "schema_version": 1,
            "checkpoint_identity": identity,
            "phase": "evaluate",
            "payload": {"evaluator_result": evaluator_result},
        },
    )
    result = runner_class._completed_result(
        plan, code, {"evaluator_result": evaluator_result}
    )
    return {
        "schema_version": 1,
        "status": "completed",
        "fingerprint": fingerprint,
        "task_index": task.index,
        "instance_id": task.instance_id,
        "pce_run_index": manifest.get("pce_run_index", 1),
        "row_sha256": case.row_sha256,
        "attempt": max_attempts,
        **result,
    }


def build_array_script(
    *,
    config: SWEVerifiedPCEConfig,
    batch_dir: Path,
    indices: Sequence[int],
    attempt: int,
    worker_module: str = "src.swe_verified_pce.worker",
    label: str = "SWE-Verified PCE",
    preparation_only: bool = False,
) -> str:
    if not indices:
        raise ValueError(f"{label} array requires at least one task")
    hpc = config.hpc
    credential_names = () if preparation_only else _credential_envs(config)
    config_path = hpc.worker_config_path
    if not config_path:
        raise ValueError("hpc.worker_config_path is required")
    index_spec = ",".join(str(index) for index in indices)
    if hpc.max_running_array_tasks:
        index_spec = f"{index_spec}%{hpc.max_running_array_tasks}"
    # Use the already-required batch directory; no auxiliary setup gate.
    log_dir = batch_dir
    job_name = f"{hpc.job_name_prefix}-{batch_dir.name[:12]}-a{attempt}"
    lines = [
        "#!/usr/bin/env bash",
        f"#SBATCH --job-name={job_name}",
        f"#SBATCH --partition={hpc.partition}",
        f"#SBATCH --cpus-per-task={hpc.cpus_per_task}",
        f"#SBATCH --mem={hpc.mem}",
        f"#SBATCH --time={hpc.time}",
        f"#SBATCH --array={index_spec}",
        f"#SBATCH --output={log_dir}/%x-%A_%a.out",
        # Slurm merges stderr into the configured stdout file by default.
        "set -euo pipefail",
        "set +x",
        f"module load {shlex.quote(hpc.python_module)}",
        f"module load {shlex.quote(hpc.container_module)}",
        *([
            f"ENV_FILE={shlex.quote(hpc.remote_env_file)}",
            'ENV_FILE="${ENV_FILE/#\\~/$HOME}"',
            'source "${ENV_FILE}"',
            *[f'test -n "${{{name}:-}}" || exit 2' for name in credential_names],
        ] if credential_names else []),
        f"BATCH_DIR={shlex.quote(str(batch_dir))}",
        'TASK_ID="$(printf "%04d" "${SLURM_ARRAY_TASK_ID}")"',
        f"ATTEMPT={attempt}",
        'ATTEMPT_ID="$(printf "%02d" "${ATTEMPT}")"',
        'TASK_MANIFEST="${BATCH_DIR}/tasks/task_${TASK_ID}.json"',
        'OUTPUT_JSON="${BATCH_DIR}/outputs/task_${TASK_ID}.json"',
        'ATTEMPT_DIR="${BATCH_DIR}/attempts/task_${TASK_ID}/attempt_${ATTEMPT_ID}"',
        'CHECKPOINT_DIR="${BATCH_DIR}/checkpoints/task_${TASK_ID}"',
        'mkdir -p "${ATTEMPT_DIR}" "${CHECKPOINT_DIR}"',
        (
            f"{shlex.quote(hpc.python_bin)} -m {shlex.quote(worker_module)} "
            f"--config {shlex.quote(config_path)} "
            '--task-manifest "${TASK_MANIFEST}" '
            '--output "${OUTPUT_JSON}" '
            '--attempt-dir "${ATTEMPT_DIR}" '
            '--checkpoint-dir "${CHECKPOINT_DIR}" '
            '--attempt "${ATTEMPT}"'
        ),
    ]
    return "\n".join(lines) + "\n"


def repository_pce_semantic_sha256(config):
    """Dataset source identity on the same fingerprint boundary as Verified."""
    if getattr(config, "mode", "swe_verified_pce") == "swe_rpg_pce":
        root = Path(__file__).resolve().parents[2]
        manifest = json.loads((config.dataset_snapshot / "manifest.json").read_text())
        return pce_semantic_sha256(config,
            additional_sources=tuple(sorted((root / "src/swe_rpg_pce").glob("*.py"))),
            third_party_identity={"swe_rpg": manifest["evaluator_files"]}, include_swebench=False)
    if getattr(config, "mode", "swe_verified_pce") == "swe_bench_pro_v2_pce":
        root = Path(__file__).resolve().parents[2]
        manifest = json.loads((config.dataset_snapshot / "manifest.json").read_text())
        return pce_semantic_sha256(config,
            additional_sources=(*sorted((root / "src/swe_bench_pro_v2_pce").glob("*.py")),
                                root / "src/swe_rpg_pce/runner.py"),
            third_party_identity={"pro_v2": {"task_bundle_revision": manifest["task_bundle_revision"],
                                            "instances_sha256": manifest["instances_sha256"]}},
            include_swebench=False)
    if getattr(config, "mode", "swe_verified_pce") == "swe_live_pce":
        root = Path(__file__).resolve().parents[2]
        manifest = json.loads((config.dataset_snapshot / "manifest.json").read_text())
        return pce_semantic_sha256(config,
            additional_sources=(root / "src/swe_live_pce.py",
                                *sorted((root / "src/swe_rpg_pce").glob("*.py")),
                                root / "src/swe_bench_pro_v2_pce/runner.py",
                                root / "src/swe_bench_pro_v2_pce/dataset.py"),
            third_party_identity={"live": manifest["evaluator_files"]}, include_swebench=False)
    return pce_semantic_sha256(config)


class SWEVerifiedPCEHPCExecutor:
    mode = "swe_verified_pce"
    worker_module = "src.swe_verified_pce.worker"
    label = "SWE-Verified PCE"
    case_from_dict = staticmethod(SWEVerifiedPCECase.from_dict)
    runner_class = SWEVerifiedPCERunner
    pce_run_index_offset = 0

    def __init__(self, config: SWEVerifiedPCEConfig, *, dataset=None) -> None:
        self.config = config
        self.runtime = SlurmTaskBatch(config.hpc)
        self.dataset = dataset
        if dataset is not None:
            self.mode = dataset.mode
            self.label = dataset.mode
            self.case_from_dict = dataset.case_from_dict
            self.runner_class = dataset.runner_class

    def execution_fingerprint(self, cases: Sequence[SWEVerifiedPCECase]) -> str:
        if self.dataset is not None:
            return execution_fingerprint(self.config, cases, semantic_sha256=repository_pce_semantic_sha256(self.config))
        return execution_fingerprint(self.config, cases)

    def evaluate(self, cases: list[SWEVerifiedPCECase]) -> list[dict[str, Any]]:
        fingerprint = self.execution_fingerprint(cases)
        batch_dir = self.config.run_dir / "hpc_tasks" / "pce" / fingerprint
        tasks = self._prepare(batch_dir, fingerprint, cases)
        window = getattr(self.config, "pce_window_size", 0)
        if not window:
            return self._evaluate_wave(batch_dir, fingerprint, tasks)
        # Only scheduling is partitioned. The original full-batch manifests,
        # task/repetition IDs, output and checkpoint paths remain unchanged.
        results = []
        for start in range(0, len(tasks), window):
            stop = min(start + window, len(tasks))
            state_dir = batch_dir / "execution_windows" / f"window_{start:04d}_{stop:04d}"
            results.extend(self._evaluate_wave(batch_dir, fingerprint, tasks[start:stop], state_dir=state_dir))
        return results

    def _evaluate_wave(self, batch_dir, fingerprint, tasks, *, state_dir=None):
        """Reuse the original transport/recovery for one bounded execution wave.

        On Controller resume earlier waves validate/reuse atomic outputs before
        reaching the unfinished wave. No second scheduler or progress ledger.
        """
        state_dir = state_dir or batch_dir
        window_label = "" if state_dir == batch_dir else "-" + state_dir.name

        def write_script(indices: Sequence[int], attempt: int) -> Path:
            if getattr(self.config, "workspace_preparation", "inline") == "separate_slurm_v1":
                from src.swe_verified_pce.workspace_preparation import prepare_before_pce
                prepare_before_pce(self, batch_dir, fingerprint, tasks, indices, attempt,
                                  window_indices=[task.index for task in tasks] if getattr(self.config, "pce_window_size", 0) else None)
            path = state_dir / f"pce_array_attempt_{attempt:02d}.sbatch"
            path.write_text(
                build_array_script(
                    config=self.config,
                    batch_dir=batch_dir,
                    indices=indices,
                    attempt=attempt,
                    worker_module=self.worker_module,
                    label=self.label,
                ),
                encoding="utf-8",
            )
            return path

        def validate(task: TaskFiles, value: dict[str, Any]) -> None:
            if value.get("fingerprint") != fingerprint:
                raise ValueError(f"{self.label} output fingerprint mismatch")
            if value.get("task_index") != task.index:
                raise ValueError(f"{self.label} output task index mismatch")
            if value.get("instance_id") != task.instance_id:
                raise ValueError(f"{self.label} output instance mismatch")
            task_manifest = json.loads(
                task.manifest_path.read_text(encoding="utf-8")
            )
            if value.get("pce_run_index", 1) != task_manifest.get(
                "pce_run_index", 1
            ):
                raise ValueError(f"{self.label} output PCE run index mismatch")
            if value.get("pce_status") not in {"completed", "agent_failed"}:
                raise AgentOutputContractError("completed worker output lacks completed PCE evidence")
            if value.get("evaluator_result", {}).get("task_outcome") == "unknown":
                raise AgentOutputContractError("retry incomplete Evaluator without rerunning Plan/Code")
            if value.get("final_validation_label") is not None:
                raise ValueError("PCE generation must not assign a validation label")

        try:
            results = self.runtime.run(
                batch_dir=state_dir,
                fingerprint=fingerprint,
                tasks=tasks,
                job_name=lambda attempt: (
                    f"{self.config.hpc.job_name_prefix}-{batch_dir.name[:12]}{window_label}-a{attempt}"
                ),
                write_script=write_script,
                validate_output=validate,
                finalize_case_failure=lambda task, value: self._finalize_agent_failure(
                    task, value, batch_dir=batch_dir, state_dir=state_dir, fingerprint=fingerprint),
            )
        except TaskAttemptsExhausted as exc:
            results = self._collect_exhausted(batch_dir, fingerprint, tasks, audit_dir=state_dir,
                                             failure_record=exc.failure_record)
        if getattr(self.config, "pce_window_size", 0) and self.config.workspace_preparation == "separate_slurm_v1":
            from src.swe_verified_pce.workspace_preparation import reclaim_unconsumed_handoffs
            if reclaim_unconsumed_handoffs(self.config, tasks):
                # Complete scientific outputs remain durable and reusable.
                # Pause admission rather than accumulating the next window.
                from src.exceptions import ControllerYield
                raise ControllerYield(batch_dir=str(batch_dir), job_id=None,
                                      reason="waiting_for_workspace_capacity_reclamation")
        with optional_diagnostic("source-access attempt index"):
            return self._attach_source_access_attempt_index(results, tasks)
        return list(results)

    def _finalize_agent_failure(self, task, value, *, batch_dir, state_dir, fingerprint):
        """Reuse Online's terminal outcome, without scoring infrastructure faults."""
        from src.optimization.online_models import scored_agent_failure, ONLINE_OUTCOME_POLICY_VERSION
        phase = value.get("terminal_phase")
        if value.get("failure_category") != "agent" or phase not in {"plan", "code"}:
            return None
        manifest = read_json(task.manifest_path)
        def same_task(item):
            return isinstance(item, dict) and all(item.get(key) == manifest.get(key)
                       for key in ("fingerprint", "task_index", "instance_id", "mode")) and (
                           item.get("pce_run_index", 1) == manifest.get("pce_run_index", 1))
        if not same_task(value) or value.get("fingerprint") != fingerprint:
            raise ValueError("terminal Agent failure identity mismatch")
        prior = []
        for path in sorted((state_dir / "failed_outputs").glob("attempt_*/" + task.output_path.name)):
            try:
                prior.append(read_json(path))
            except ValueError:
                # An unreadable Worker envelope is not proof of an Agent
                # failure. Preserve its bytes; do not count it toward zero.
                continue
        failures = {item["attempt"]: item for item in [*prior, value]
                    if same_task(item) and item.get("failure_category") == "agent"
                    and item.get("terminal_phase") == phase and isinstance(item.get("attempt"), int)}
        if len(failures) < getattr(self.config, phase).max_attempts:
            return None
        case = self.case_from_dict(manifest["case"])
        expected = checkpoint_identity(case, execution_fingerprint=fingerprint)
        checkpoints = {}
        directory = batch_dir / "checkpoints" / f"task_{task.index:04d}"
        for name in ("plan", "code"):
            payload = phase_checkpoint(directory, expected, name)
            if payload is not None:
                checkpoints[name] = payload
        if phase in checkpoints:
            return None  # A valid atomic phase already exists; resume it, not a zero.
        plan, code = checkpoints.get("plan", {}), checkpoints.get("code", {})
        evidence = {"plan": plan.get("plan", ""), "patch": code.get("patch", ""),
                    "plan_trajectory": plan.get("trajectory", []),
                    "code_trajectory": code.get("trajectory", [])}
        # Preserve the last failed phase's raw trajectory, including any
        # rejected submission. Never invent a valid Plan or patch.
        evidence[phase + "_trajectory"] = value.get("failure_trajectory", [])
        outcome = scored_agent_failure(phase=phase, reason=value["terminal_reason"], evidence=evidence)
        result = {
            "schema_version": 1, "status": "completed", "pce_status": "agent_failed",
            "outcome_policy_version": ONLINE_OUTCOME_POLICY_VERSION,
            "mode": self.mode, "fingerprint": fingerprint,
            "task_index": task.index, "instance_id": task.instance_id,
            "pce_run_index": manifest.get("pce_run_index", 1),
            "attempt": value["attempt"], "agent_failure_attempts": sorted(failures),
            "last_worker_output": value, "final_validation_label": None,
            **outcome.to_worker_payload(),
        }
        rejected = code_rejections(directory, expected)
        if rejected:
            result["code_rejections"] = rejected
        # This is a Host outcome envelope, not a rewrite of scientific output.
        atomic_json(task.output_path, result)
        return result

    def _attach_source_access_attempt_index(
        self,
        results: Sequence[dict[str, Any]],
        tasks: Sequence[TaskFiles],
    ) -> list[dict[str, Any]]:
        """Index all attempt logs so review does not start from raw trajectories."""

        tasks_by_index = {task.index: task for task in tasks}
        indexed: list[dict[str, Any]] = []
        for original in results:
            result = dict(original)
            task = tasks_by_index.get(int(result["task_index"]))
            if task is None:
                raise ValueError("PCE result has no matching task for source audit")
            paths = sorted(task.attempts_dir.glob("attempt_*/source_access.jsonl"))
            attempts = [
                {
                    "attempt": path.parent.name,
                    "log_relative_path": path.relative_to(
                        self.config.run_dir
                    ).as_posix(),
                    "log_sha256": file_sha256(path),
                    "summary": summarize_source_access_logs([path]),
                }
                for path in paths
            ]
            source_access = dict(result.get("source_access", {}))
            source_access.update(
                {
                    "all_attempts_summary": summarize_source_access_logs(paths),
                    "attempts": attempts,
                }
            )
            result["source_access"] = source_access
            indexed.append(result)
        return indexed

    def _prepare(
        self,
        batch_dir: Path,
        fingerprint: str,
        cases: Sequence[SWEVerifiedPCECase],
    ) -> list[TaskFiles]:
        tasks: list[TaskFiles] = []
        run_indices: Counter[str] = Counter()
        for index, case in enumerate(cases):
            run_indices[case.instance_id] += 1
            task_id = f"{index:04d}"
            manifest_path = batch_dir / "tasks" / f"task_{task_id}.json"
            output_path = batch_dir / "outputs" / f"task_{task_id}.json"
            attempts_dir = batch_dir / "attempts" / f"task_{task_id}"
            payload = {
                "schema_version": 1,
                "mode": self.mode,
                "fingerprint": fingerprint,
                "task_index": index,
                "instance_id": case.instance_id,
                "pce_run_index": run_indices[case.instance_id] + self.pce_run_index_offset,
                "case": case.to_dict(),
            }
            if manifest_path.is_file():
                if json.loads(manifest_path.read_text(encoding="utf-8")) != payload:
                    raise RuntimeError(
                        f"PCE task manifest identity mismatch: {manifest_path}"
                    )
            else:
                atomic_json(manifest_path, payload)
            tasks.append(
                TaskFiles(
                    index, case.instance_id, manifest_path, output_path, attempts_dir
                )
            )
        atomic_json(
            batch_dir / "manifest.json",
            {
                "schema_version": 1,
                "mode": self.mode,
                "fingerprint": fingerprint,
                "task_count": len(tasks),
                "instance_ids": [case.instance_id for case in cases],
            },
        )
        return tasks

    def _collect_exhausted(
        self,
        batch_dir: Path,
        fingerprint: str,
        tasks: Sequence[TaskFiles],
        *,
        audit_dir: Path | None = None,
        failure_record: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        max_attempts = self.config.hpc.max_task_attempts
        rejected_paths = {item.get("output_path") for item in (failure_record or {}).get("details", [])}
        for task in tasks:
            value: dict[str, Any] = {}
            read_error = None
            try:
                if task.output_path.is_file():
                    loaded = json.loads(task.output_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        value = loaded
            except (OSError, ValueError) as exc:
                if str(task.output_path) not in rejected_paths:
                    raise
                # The final rejected output may itself be unreadable. Retain
                # it in place; do not lose the authoritative exhaustion record.
                read_error = f"{type(exc).__name__}: {exc}"
            # A Worker may claim completion but fail Host validation. The
            # durable batch decision, not that claim, identifies exhausted tasks.
            if value.get("status") == "completed" and str(task.output_path) not in rejected_paths:
                results.append(value)
                continue
            slurm = None
            with optional_diagnostic("exhausted scheduler status read"):
                statuses = list(task.attempts_dir.glob("attempt_*/slurm_status.json"))
                slurm_path = max(statuses, key=lambda path: int(path.parent.name.split("_")[-1])) if statuses else None
                if slurm_path is not None:
                    slurm = json.loads(slurm_path.read_text(encoding="utf-8"))
            results.append(
                {
                    "schema_version": 1,
                    "status": "incomplete",
                    "pce_status": "incomplete",
                    "mode": self.mode,
                    "fingerprint": fingerprint,
                    "task_index": task.index,
                    "instance_id": task.instance_id,
                    "pce_run_index": json.loads(
                        task.manifest_path.read_text(encoding="utf-8")
                    ).get("pce_run_index", 1),
                    "attempts_exhausted": max_attempts,
                    "failure_record": failure_record or {},
                    "last_worker_output": value or None,
                    **({"last_worker_output_read_error": read_error} if read_error else {}),
                    "last_slurm_status": slurm,
                    "evidence_root": str(task.attempts_dir),
                    "final_validation_label": None,
                }
            )
        with optional_diagnostic("exhausted collection summary"):
            atomic_json(
                (audit_dir or batch_dir) / "exhausted_collection.json",
                {
                    "schema_version": 1,
                    "fingerprint": fingerprint,
                    "incomplete_instance_ids": [
                        item["instance_id"]
                        for item in results
                        if item["status"] == "incomplete"
                    ],
                },
            )
        return results
