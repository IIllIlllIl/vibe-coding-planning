"""One identity-bound, container-isolated SWE-Verified PCE execution."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import time
from typing import Any, Callable

from src.agents import code_agent, plan_agent
from src.agents.pce_backend import agent_runner
from src.agents.plan_submission import SPLIT_CODE_PROTOCOL
from src.artifact_policy import mark_private_artifact_dir
from src.config import AgentConfig, Config, EvaluatorConfig, PromptConfig, SystemConfig
from src.environment.apptainer_env import ApptainerEnvironment, ApptainerSifCache
from src.environment.docker_env import DockerCapacityWindow
from src.environment.repository_baseline import restore_repository_to_base
from src.environment.repository_history import (
    RepositoryHistoryCache,
    install_repository_history_bundle,
)
from src.environment.source_access import (
    SOURCE_ACCESS_POLICY_VERSION,
    extract_http_urls,
    summarize_source_access_log,
)
from src.exceptions import AgentTaskError, FatalError
from src.optimization.audit import AuditedModel, JsonlLogger, optional_diagnostic
from src.optimization.hpc.task_batch import atomic_json, read_json
from src.swe_verified_pce.config import SWEVerifiedPCEConfig
from src.swe_verified_pce.dataset import file_sha256
from src.swe_verified_pce.evaluator import evaluate_swe_verified_apptainer, SWEVerifiedEvaluatorOperationalError
from src.swe_verified_pce.models import SWEVerifiedPCECase
from src.swe_verified_pce.workspace_preparation import PHASES, claim_workspace


Evaluator = Callable[..., dict[str, Any]]


def code_rejections(checkpoint_dir: Path, identity: str) -> list[dict]:
    path = checkpoint_dir / "code_rejections.json"
    if not path.is_file():
        return []
    value = read_json(path)
    if value.get("checkpoint_identity") != identity:
        raise FatalError(f"PCE Code rejection identity mismatch: {path}")
    return value["rejections"]


def phase_checkpoint(checkpoint_dir: Path, identity: str, phase: str) -> dict | None:
    """One validity decision shared by preparation, execution and finalization."""
    path = checkpoint_dir / f"{phase}.json"
    if not path.is_file():
        return None
    value = read_json(path)
    if value.get("checkpoint_identity") != identity:
        raise FatalError(f"PCE checkpoint identity mismatch: {path}")
    if value.get("phase") != phase or not isinstance(value.get("payload"), dict):
        raise FatalError(f"invalid PCE checkpoint: {path}")
    if phase == "code" and any(item["checkpoint_sha256"] == file_sha256(path)
                              for item in code_rejections(checkpoint_dir, identity)):
        return None
    if phase == "evaluate" and value["payload"].get("evaluator_result", {}).get("task_outcome") == "unknown":
        return None
    return dict(value["payload"])


class SWEVerifiedPCERunner:
    _apptainer_login_shell = True

    def __init__(
        self,
        config: SWEVerifiedPCEConfig,
        capacity_window: DockerCapacityWindow,
        *,
        checkpoint_dir: Path,
        checkpoint_identity: str,
        attempt_dir: Path,
        evaluator: Evaluator = evaluate_swe_verified_apptainer,
    ) -> None:
        self.config = config
        self.capacity_window = capacity_window
        self.checkpoint_dir = checkpoint_dir
        self.checkpoint_identity = checkpoint_identity
        self.attempt_dir = attempt_dir
        self.evaluator = evaluator
        mark_private_artifact_dir(attempt_dir)
        mark_private_artifact_dir(checkpoint_dir)
        self.audit = JsonlLogger(attempt_dir / "audit_events.jsonl")
        self.usage = self.audit
        self.source_access_path = attempt_dir / "source_access.jsonl"
        with optional_diagnostic("source-access index initialization"):
            self.source_access_path.parent.mkdir(parents=True, exist_ok=True)
            self.source_access_path.touch(exist_ok=True)

    def _authority_relative_path(self, path: Path) -> str:
        """Represent retained artifacts relative to the canonical run root."""

        try:
            return path.relative_to(self.config.run_dir).as_posix()
        except ValueError as exc:
            raise FatalError(
                f"PCE artifact is outside the canonical run directory: {path}"
            ) from exc

    def _agent_config(self, model: Any) -> AgentConfig:
        return AgentConfig(
            max_steps=model.max_steps,
            cost_limit=model.cost_limit,
            timeout=model.timeout,
            temperature=model.temperature,
            thinking=model.thinking,
        )

    def _base_config(self, model: Any) -> Config:
        return Config(
            system=SystemConfig(
                n=1,
                optimization_info_level=1,
                model=model.model,
                api_base=model.api_base,
                dataset=getattr(self.config, "dataset", "SWE-bench/SWE-bench_Verified"),
                dataset_type=getattr(self.config, "dataset_type", "swe_verified"),
                language_filter="",
                instances=[],
                output_dir=str(self.attempt_dir),
                batch_id=getattr(self.config, "mode", "swe_verified_pce"),
                skip_completed_rounds=True,
            ),
            prompts=PromptConfig(
                plan_generation_prompt=self.config.plan_prompt,
                plan_instance_template=self.config.plan_instance_template,
                code_generation_prompt=self.config.code_prompt,
                code_instance_template=self.config.code_instance_template,
                nrpv_block=self.config.nrpv_block,
            ),
            docker=self.config.docker,
            agent=self._agent_config(model),
            evaluator=EvaluatorConfig(timeout=0),
            api_key=__import__("os").environ[model.api_key_env] if model.api_key_env else "",
        )

    def _checkpoint(self, phase: str) -> dict[str, Any] | None:
        value = phase_checkpoint(self.checkpoint_dir, self.checkpoint_identity, phase)
        if value is not None:
            self.audit.write_optional("pce_phase_resumed", phase=phase,
                                      path=str(self.checkpoint_dir / f"{phase}.json"))
        return value

    def _save_checkpoint(self, phase: str, payload: dict[str, Any]) -> None:
        result = payload.get("evaluator_result", {})
        if phase == "evaluate" and result.get("terminal_kind") == "code_patch_not_applied":
            attempts = result.get("code_patch_attempts", [])
            rejected = bool(attempts) and all(
                item.get("preflight_returncode") == 1 or (
                    item.get("preflight_returncode") == 0 and item.get("apply_returncode") == 1)
                for item in attempts)
            raise SWEVerifiedEvaluatorOperationalError("Coder patch could not be applied",
                outcome_reason="code_patch_not_applied",
                retry_disposition="retry_code" if rejected else "retry_same_phase", evidence=result)
        if phase == "evaluate" and result.get("task_outcome") == "unknown":
            raise SWEVerifiedEvaluatorOperationalError(
                "Evaluator produced no usable task outcome", outcome_reason=result.get("outcome_reason", "unknown"),
                retry_disposition="retry_same_phase", evidence=result)
        atomic_json(
            self.checkpoint_dir / f"{phase}.json",
            {
                "schema_version": 1,
                "checkpoint_identity": self.checkpoint_identity,
                "phase": phase,
                "payload": payload,
                **({"producer_attempt": str(self.attempt_dir)} if phase == "code" else {}),
            },
        )

    def _reject_code(self, error, code):
        """Preserve the rejected submission before invalidating its reuse."""
        feedback = ("Your previous code patch could not be applied to the evaluation repository. "
                    "Review the patch against the frozen base and submit a corrected implementation.")
        if self.config.code_submission_protocol == SPLIT_CODE_PROTOCOL:
            feedback += " Keep diagnostic/test changes in test_patch, separate from code_patch."
        digest = file_sha256(self.checkpoint_dir / "code.json")
        history = code_rejections(self.checkpoint_dir, self.checkpoint_identity)
        if not any(item["checkpoint_sha256"] == digest for item in history):
            history.append({"checkpoint_sha256": digest, "submission": code,
                            "feedback": feedback, "evaluator_evidence": error.evidence})
            atomic_json(self.checkpoint_dir / "code_rejections.json", {
                "checkpoint_identity": self.checkpoint_identity, "rejections": history})
        failure = AgentTaskError(feedback, phase="code", reason="code_patch_not_applicable",
                                 trajectory=code["trajectory"])
        failure.evidence = error.evidence  # Host/learning evidence, never Coder feedback.
        raise failure from error

    def _verify_sif(self, case: SWEVerifiedPCECase) -> None:
        expected = Path(case.image.sif_path)
        cache_path = ApptainerSifCache(
            self.config.container.sif_cache_dir, self.capacity_window
        ).sif_path(case.image.requested_ref)
        if cache_path != expected:
            raise FatalError(
                f"frozen SIF path differs from runtime cache identity: {cache_path} != {expected}"
            )
        if not expected.is_file():
            raise FatalError(f"frozen SIF is missing: {expected}")
        if expected.stat().st_size != case.image.sif_bytes:
            raise FatalError(f"frozen SIF size mismatch: {expected}")
        if file_sha256(expected) != case.image.sif_sha256:
            raise FatalError(f"frozen SIF hash mismatch: {expected}")

    def _environment(
        self,
        case: SWEVerifiedPCECase,
        *,
        timeout: int,
        phase: str,
        host_workdir: Path | None = None,
        initialize_host_workdir: bool = True,
    ) -> ApptainerEnvironment:
        return ApptainerEnvironment(
            image=case.image.requested_ref,
            cwd=self.config.docker.workdir,
            sif_cache_dir=self.config.container.sif_cache_dir,
            capacity_window=self.capacity_window,
            timeout=timeout,
            writable_tmpfs=self.config.container.writable_tmpfs,
            network_disabled=getattr(self.config, "agent_network_disabled", False),
            login_shell=self._apptainer_login_shell,
            run_args=self._agent_container_run_args(),
            git_safe_directories=[self.config.docker.workdir],
            host_workdir=host_workdir,
            initialize_host_workdir=host_workdir is not None and initialize_host_workdir,
            isolate_tmp=True,
            masked_container_paths=["/opt/miniconda3/pkgs"],
            source_access_prompt_urls=list(extract_http_urls(case.issue_description)),
            source_access_log_path=self.source_access_path,
            source_access_context={
                "instance_id": case.instance_id,
                "phase": phase,
            },
        )

    @staticmethod
    def _agent_container_run_args() -> list[str]:
        return ["--containall", "--no-mount", "cwd"]

    def _restore_agent_repository(
        self,
        env: ApptainerEnvironment,
        case: SWEVerifiedPCECase,
        *,
        phase: str,
        host_workdir: Path,
        evidence_dir: Path,
        timeout: int,
        history_bundle: Path,
    ) -> None:
        install_evidence = install_repository_history_bundle(
            repository_dir=host_workdir,
            bundle=history_bundle,
            base_commit=case.base_commit,
        )
        self.audit.write_optional("repository_history_installed", phase=phase, evidence=install_evidence)
        restore_repository_to_base(
            env,
            case.base_commit,
            phase=phase,
            evidence_dir=evidence_dir,
            timeout=timeout,
            prune_future_history=False,
        )

    def _ensure_repository_history(
        self,
        case: SWEVerifiedPCECase,
    ) -> tuple[Path, dict[str, Any]]:
        cache = RepositoryHistoryCache(
            self.config.container.sif_cache_dir.parent
            / "repository-history-cache-v1"
        )
        existing = cache.validate(
            sif_sha256=case.image.sif_sha256,
            base_commit=case.base_commit,
        )
        if existing is not None:
            return existing

        workspace = self.attempt_dir / "workspaces" / "history_preclean"
        self._cleanup(workspace)
        env: ApptainerEnvironment | None = None
        try:
            env = self._environment(
                case,
                timeout=self.config.plan.timeout,
                phase="history_preclean",
                host_workdir=workspace,
            )
            return cache.ensure(
                env=env,
                repository_dir=workspace,
                sif_sha256=case.image.sif_sha256,
                base_commit=case.base_commit,
                instance_id=case.instance_id,
                timeout=self.config.plan.timeout,
            )
        finally:
            if env is not None:
                self._best_effort_environment_cleanup(
                    env,
                    phase="history_preclean",
                )
            self._best_effort_workspace_cleanup(
                workspace,
                phase="history_preclean",
            )

    @staticmethod
    def _cleanup(path: Path) -> None:
        if path.exists():
            shutil.rmtree(path)

    def _best_effort_environment_cleanup(
        self, env: ApptainerEnvironment, *, phase: str
    ) -> None:
        try:
            env.cleanup()
        except Exception as exc:
            self.audit.write_optional(
                "swe_verified_pce_environment_cleanup_failed",
                phase=phase,
                error_type=type(exc).__name__,
                error=str(exc),
            )

    def _best_effort_workspace_cleanup(self, path: Path, *, phase: str) -> None:
        try:
            self._cleanup(path)
        except Exception as exc:
            self.audit.write_optional(
                "swe_verified_pce_workspace_cleanup_failed",
                phase=phase,
                path=str(path),
                error_type=type(exc).__name__,
                error=str(exc),
            )

    def _capture_code_workspace_evidence(
        self,
        env: ApptainerEnvironment,
        *,
        submitted_patch: str,
    ) -> dict[str, Any]:
        """Freeze the Agent-owned implementation/diagnostic split."""

        commands = {
            "staged_patch": "git diff --cached --binary --full-index",
            "staged_paths": "git diff --cached --name-only",
            "unstaged_patch": "git diff --binary --full-index",
            "untracked_paths": "git ls-files --others --exclude-standard",
            "status": "git status --porcelain=v1 --untracked-files=all",
        }
        observations: dict[str, dict[str, Any]] = {}
        for name, command in commands.items():
            observation = dict(env.execute(command, timeout=120))
            observations[name] = {
                "command": command,
                "returncode": observation.get("returncode"),
                "output": str(observation.get("output", "")),
            }
            if observation.get("returncode") != 0:
                raise RuntimeError(
                    f"could not capture Code workspace {name}: "
                    f"{str(observation.get('output', ''))[:500]}"
                )

        unstaged_patch = observations["unstaged_patch"]["output"]
        unstaged_path = self.attempt_dir / "unstaged_diagnostic_changes.patch"
        unstaged_path.write_text(unstaged_patch, encoding="utf-8")
        staged_patch = observations["staged_patch"]["output"]
        evidence = {
            "schema_version": 1,
            "policy": "agent_classified_staged_implementation_v1",
            "implementation_submission": {
                "staged_paths": observations["staged_paths"]["output"].splitlines(),
                "observed_patch_sha256": hashlib.sha256(
                    staged_patch.encode()
                ).hexdigest(),
                "agent_submission_sha256": hashlib.sha256(
                    submitted_patch.encode()
                ).hexdigest(),
                "comparison": "terminal_newlines_ignored",
                "matches_agent_submission": (
                    staged_patch.rstrip("\n") == submitted_patch.rstrip("\n")
                ),
            },
            "diagnostic_changes": {
                "unstaged_patch_relative_path": self._authority_relative_path(
                    unstaged_path
                ),
                "unstaged_patch_sha256": hashlib.sha256(
                    unstaged_patch.encode()
                ).hexdigest(),
                "unstaged_patch_chars": len(unstaged_patch),
                "untracked_paths": observations["untracked_paths"][
                    "output"
                ].splitlines(),
            },
            "repository_status": observations["status"],
        }
        atomic_json(self.attempt_dir / "code_workspace_evidence.json", evidence)
        return evidence

    def prepare_workspace(self, case: SWEVerifiedPCECase, phase: str) -> dict[str, Any]:
        """Run existing SIF/history/base preparation only, without an Agent/eval."""
        if phase not in PHASES:
            raise ValueError("unsupported PCE workspace preparation phase")
        if self._checkpoint(phase) is not None:
            return {"workspace_status": "checkpoint_reused", "prepared_repository_relative_path": None}
        started = time.monotonic()
        self._verify_sif(case)
        verified = time.monotonic()
        workspace = self.attempt_dir / "workspaces" / phase
        self._cleanup(workspace)
        target = self.attempt_dir / "prepared_repository"
        if target.exists():
            raise FatalError("completed preparation handoff already exists in this attempt")
        env = None
        try:
            env = self._environment(case, timeout=self.config.plan.timeout,
                                    phase="prepare_" + phase, host_workdir=workspace)
            initialized = time.monotonic()
            if phase != "evaluate":
                bundle, manifest = self._ensure_repository_history(case)
                self.audit.write_optional("repository_history_artifact", evidence={**manifest, "bundle": str(bundle)})
                self._restore_agent_repository(env, case, phase=phase, host_workdir=workspace,
                    evidence_dir=self.attempt_dir / "repository_baselines" / phase,
                    timeout=self.config.plan.timeout, history_bundle=bundle)
            else:
                from src.environment.repository_baseline import verify_swebench_evaluator_repository
                verify_swebench_evaluator_repository(env, case.base_commit, phase="evaluate",
                    evidence_dir=self.attempt_dir / "repository_baselines" / phase,
                    timeout=self.config.plan.timeout)
            restored = time.monotonic()
        finally:
            if env is not None:
                self._best_effort_environment_cleanup(env, phase="prepare_" + phase)
        workspace.rename(target)
        result = {"workspace_status": "ready",
                  "prepared_repository_relative_path": target.relative_to(self.config.run_dir).as_posix(),
                  "timing_seconds": {"sif_verification": verified - started,
                     "environment_initialization": initialized - verified,
                     "repository_preparation": restored - initialized,
                     "total": time.monotonic() - started}}
        # Worker output is the preparation handoff; do not duplicate it here.
        return result

    def run(self, case: SWEVerifiedPCECase, *, workspaces_dir: Path | None = None) -> dict[str, Any]:
        prepared = getattr(self.config, "workspace_preparation", "inline") == "separate_slurm_v1"
        workspace_root = self.attempt_dir / "workspaces" if workspaces_dir is None else workspaces_dir
        if prepared and workspaces_dir is not None:
            raise ValueError("prepared workspaces require the shared attempt directory")
        self._verify_sif(case)
        plan_checkpoint = self._checkpoint("plan")
        code_checkpoint = self._checkpoint("code")
        history_bundle: Path | None = None
        if not prepared and (plan_checkpoint is None or code_checkpoint is None):
            history_bundle, history_manifest = self._ensure_repository_history(case)
            self.audit.write_optional("repository_history_artifact", evidence={**history_manifest, "bundle": str(history_bundle)})
        if plan_checkpoint is None:
            assert prepared or history_bundle is not None
            plan_workspace = workspace_root / "plan"
            if prepared:
                claim_workspace(self, case, "plan", plan_workspace)
            else:
                self._cleanup(plan_workspace)
            env: ApptainerEnvironment | None = None
            try:
                env = self._environment(
                    case,
                    timeout=self.config.plan.timeout,
                    phase="plan",
                    host_workdir=plan_workspace,
                    **({"initialize_host_workdir": False} if prepared else {}),
                )
                if not prepared:
                    self._restore_agent_repository(
                        env,
                        case,
                        phase="plan",
                        host_workdir=plan_workspace,
                        evidence_dir=self.attempt_dir / "repository_baselines" / "plan",
                        timeout=self.config.plan.timeout,
                        history_bundle=history_bundle,
                    )
                submission_protocol = getattr(
                    self.config,
                    "plan_submission_protocol",
                    "legacy_stdout_v1",
                )
                plan, trajectory = agent_runner(plan_agent.run, role="plan", config=self.config,
                    case=case, workspace=plan_workspace, attempt_dir=self.attempt_dir,
                    source_access_path=self.source_access_path, usage=self.usage)(
                    self._base_config(self.config.plan),
                    case.issue_description,
                    env,
                    **({"planning_rules": self.config.planning_rules}
                       if getattr(self.config, "planning_rules", "") else {}),
                    model_wrapper=lambda model: AuditedModel(
                        model,
                        self.usage,
                        phase="plan",
                        context={
                            "instance_id": case.instance_id,
                            "mode": getattr(self.config, "mode", "swe_verified_pce"),
                        },
                    ),
                    failure_trajectory_path=self.attempt_dir / "plan_failure.json",
                    require_direct_submission=(
                        submission_protocol
                        in {
                            plan_agent.DIRECT_NRPV_PROTOCOL,
                            plan_agent.DIRECT_MARKDOWN_PROTOCOL,
                            plan_agent.DIRECT_MARKDOWN_TEMPLATE_PROTOCOL,
                            plan_agent.DIRECT_BOUNDED_MARKDOWN_PROTOCOL,
                            plan_agent.DIRECT_HUMAN_BOUNDED_MARKDOWN_PROTOCOL,
                        }
                    ),
                    direct_submission_protocol=submission_protocol,
                )
                plan_checkpoint = {
                    "plan": plan,
                    "plan_sha256": hashlib.sha256(plan.encode()).hexdigest(),
                    "submission_protocol": submission_protocol,
                    "trajectory": list(trajectory),
                }
                if submission_protocol in {
                    plan_agent.DIRECT_BOUNDED_MARKDOWN_PROTOCOL,
                    plan_agent.DIRECT_HUMAN_BOUNDED_MARKDOWN_PROTOCOL,
                }:
                    start_marker = (
                        plan_agent.DIRECT_HUMAN_PLAN_MARKER
                        if submission_protocol
                        == plan_agent.DIRECT_HUMAN_BOUNDED_MARKDOWN_PROTOCOL
                        else plan_agent.DIRECT_PLAN_MARKER
                    )
                    end_marker = (
                        plan_agent.DIRECT_HUMAN_PLAN_END_MARKER
                        if submission_protocol
                        == plan_agent.DIRECT_HUMAN_BOUNDED_MARKDOWN_PROTOCOL
                        else plan_agent.DIRECT_PLAN_END_MARKER
                    )
                    raw_submission = plan_agent.direct_plan_terminal_response(
                        trajectory,
                        start_marker=start_marker,
                    )
                    if raw_submission is None:
                        raise FatalError(
                            "bounded Plan submission is absent from its trajectory"
                        )
                    plan_checkpoint.update(
                        {
                            "raw_plan_submission": raw_submission,
                            "raw_plan_submission_sha256": hashlib.sha256(
                                raw_submission.encode()
                            ).hexdigest(),
                            "plan_boundary": {
                                "start_marker": start_marker,
                                "end_marker": end_marker,
                            },
                        }
                    )
                self._save_checkpoint("plan", plan_checkpoint)
            finally:
                if env is not None:
                    self._best_effort_environment_cleanup(env, phase="plan")
                self._best_effort_workspace_cleanup(plan_workspace, phase="plan")

        if code_checkpoint is None:
            assert prepared or history_bundle is not None
            plan_text = str(plan_checkpoint["plan"])
            recorded_plan_sha256 = plan_checkpoint.get("plan_sha256")
            if recorded_plan_sha256 is not None and recorded_plan_sha256 != (
                hashlib.sha256(plan_text.encode()).hexdigest()
            ):
                raise FatalError("PCE Plan checkpoint content hash mismatch")
            code_workspace = workspace_root / "code"
            if prepared:
                claim_workspace(self, case, "code", code_workspace)
            else:
                self._cleanup(code_workspace)
            env: ApptainerEnvironment | None = None
            try:
                env = self._environment(
                    case,
                    timeout=self.config.code.timeout,
                    phase="code",
                    host_workdir=code_workspace,
                    **({"initialize_host_workdir": False} if prepared else {}),
                )
                if not prepared:
                    self._restore_agent_repository(
                        env,
                        case,
                        phase="code",
                        host_workdir=code_workspace,
                        evidence_dir=self.attempt_dir / "repository_baselines" / "code",
                        timeout=self.config.code.timeout,
                        history_bundle=history_bundle,
                    )
                base_code_config = self._base_config(self.config.code)
                code_config = replace(
                    base_code_config,
                    prompts=replace(
                        base_code_config.prompts,
                        plan_generation_prompt="",
                        plan_instance_template="",
                    ),
                )
                rejected = code_rejections(self.checkpoint_dir, self.checkpoint_identity)
                retry_context = (json.dumps({"feedback": rejected[-1]["feedback"],
                    "code_patch": rejected[-1]["submission"]["patch"],
                    "test_patch": rejected[-1]["submission"].get("test_patch", "")}, ensure_ascii=False)
                    if rejected else "")
                split = self.config.code_submission_protocol == SPLIT_CODE_PROTOCOL
                submitted, trajectory = agent_runner(code_agent.run, role="code", config=self.config,
                    case=case, workspace=code_workspace, attempt_dir=self.attempt_dir,
                    source_access_path=self.source_access_path, usage=self.usage)(
                    code_config,
                    plan_text,
                    case.issue_description,
                    env,
                    model_wrapper=lambda model: AuditedModel(
                        model,
                        self.usage,
                        phase="code",
                        context={
                            "instance_id": case.instance_id,
                            "mode": getattr(self.config, "mode", "swe_verified_pce"),
                        },
                    ),
                    failure_trajectory_path=self.attempt_dir / "code_failure.json",
                    phase_timeout_seconds=None,
                    **({"submission_protocol": SPLIT_CODE_PROTOCOL} if split else {}),
                    **({"code_retry_context": retry_context} if retry_context else {}),
                )
                raw_patch = submitted["code_patch"] if split else submitted
                submission = {
                    "policy": SPLIT_CODE_PROTOCOL if split else "agent_classified_staged_implementation_v1",
                    "patch_sha256": hashlib.sha256(raw_patch.encode()).hexdigest(),
                    "empty_submission": not bool(raw_patch.strip()),
                    "host_patch_transformation": False,
                }
                # Submission metadata is retained in the code checkpoint.
                code_checkpoint = {
                    "raw_patch": raw_patch,
                    "patch": raw_patch,
                    "patch_submission": submission,
                    "workspace_evidence": {},
                    "trajectory": list(trajectory),
                    **({"test_patch": submitted["test_patch"],
                        "test_patch_sha256": hashlib.sha256(submitted["test_patch"].encode()).hexdigest()}
                       if split else {}),
                }
                # The submission is the resume boundary. Evidence collection
                # and cleanup after this point cannot trigger another Agent.
                self._save_checkpoint("code", code_checkpoint)
                if not split:
                    # Legacy submissions lack a first-class test patch. New
                    # split submissions already preserve both exact artifacts.
                    try:
                        workspace_evidence = self._capture_code_workspace_evidence(
                            env, submitted_patch=raw_patch,
                        )
                        code_checkpoint["workspace_evidence"] = workspace_evidence
                        self._save_checkpoint("code", code_checkpoint)
                    except Exception as exc:
                        self.audit.write_optional(
                            "swe_verified_pce_workspace_evidence_incomplete",
                            error_type=type(exc).__name__, error=str(exc),
                        )
            finally:
                if env is not None:
                    self._best_effort_environment_cleanup(env, phase="code")
                self._best_effort_workspace_cleanup(code_workspace, phase="code")

        evaluator_checkpoint = self._checkpoint("evaluate")
        if evaluator_checkpoint is None:
            eval_workspace = workspace_root / "evaluate"
            if prepared:
                claim_workspace(self, case, "evaluate", eval_workspace)
            else:
                self._cleanup(eval_workspace)
            try:
                evaluator_options: dict[str, Any] = {
                    **({"repository_prepared": True} if prepared else {}),
                    "container": self.config.container,
                    "capacity_window": self.capacity_window,
                    "workdir": self.config.docker.workdir,
                    "phase_workdir": eval_workspace,
                    "repository_baseline_dir": (
                        self.attempt_dir / "repository_baselines" / "evaluate"
                    ),
                    "command_timeout": self.config.plan.timeout,
                    "result_callback": lambda result: self._save_checkpoint(
                        "evaluate", {"evaluator_result": result}
                    ),
                    "cleanup_error_callback": lambda exc: self.audit.write_optional(
                        "swe_verified_pce_environment_cleanup_failed",
                        phase="evaluate",
                        error_type=type(exc).__name__,
                        error=str(exc),
                    ),
                }
                evaluator_result = self.evaluator(
                    str(code_checkpoint["patch"]), case, **evaluator_options
                )
                # Custom evaluators may return without using result_callback.
                self._save_checkpoint("evaluate", {"evaluator_result": evaluator_result})
            except SWEVerifiedEvaluatorOperationalError as exc:
                if exc.retry_disposition == "retry_code":
                    self._reject_code(exc, code_checkpoint)
                raise
            finally:
                self._best_effort_workspace_cleanup(eval_workspace, phase="evaluate")
            evaluator_checkpoint = {"evaluator_result": evaluator_result}

        result = self._completed_result(
            plan_checkpoint, code_checkpoint, evaluator_checkpoint
        )
        rejected = code_rejections(self.checkpoint_dir, self.checkpoint_identity)
        if rejected:
            result["code_rejections"] = rejected
        with optional_diagnostic("source-access summary"):
            result["source_access"] = {
                "policy_version": SOURCE_ACCESS_POLICY_VERSION,
                "log_relative_path": self._authority_relative_path(
                    self.source_access_path
                ),
                "log_sha256": file_sha256(self.source_access_path),
                "summary": summarize_source_access_log(self.source_access_path),
            }
        return result

    @staticmethod
    def _completed_result(
        plan_checkpoint: dict[str, Any],
        code_checkpoint: dict[str, Any],
        evaluator_checkpoint: dict[str, Any],
    ) -> dict[str, Any]:
        plan = str(plan_checkpoint["plan"])
        result = {
            "pce_status": "completed",
            "terminal_phase": "evaluate",
            "terminal_reason": str(
                evaluator_checkpoint["evaluator_result"].get(
                    "terminal_kind", "completed"
                )
            ),
            "plan": plan,
            "plan_sha256": str(
                plan_checkpoint.get(
                    "plan_sha256", hashlib.sha256(plan.encode()).hexdigest()
                )
            ),
            "plan_trajectory": list(plan_checkpoint["trajectory"]),
            "raw_patch": str(
                code_checkpoint.get("raw_patch", code_checkpoint["patch"])
            ),
            "patch": str(code_checkpoint["patch"]),
            "patch_sha256": str(
                code_checkpoint.get("patch_submission", {}).get("patch_sha256", "")
            ),
            "patch_submission": dict(code_checkpoint.get("patch_submission", {})),
            "code_workspace_evidence": dict(
                code_checkpoint.get("workspace_evidence", {})
            ),
            "code_trajectory": list(code_checkpoint["trajectory"]),
            "evaluator_result": dict(evaluator_checkpoint["evaluator_result"]),
            "final_validation_label": None,
            **({key: code_checkpoint[key] for key in ("test_patch", "test_patch_sha256")}
               if "test_patch" in code_checkpoint else {}),
        }
        for key in (
            "raw_plan_submission",
            "raw_plan_submission_sha256",
            "plan_boundary",
        ):
            if key in plan_checkpoint:
                result[key] = plan_checkpoint[key]
        return result


def checkpoint_identity(
    case: SWEVerifiedPCECase,
    *,
    execution_fingerprint: str,
) -> str:
    value = {
        "schema": 1,
        "execution_fingerprint": execution_fingerprint,
        "instance_id": case.instance_id,
        "row_sha256": case.row_sha256,
        "image_ref": case.image.requested_ref,
        "oci_digest": case.image.oci_digest,
        "sif_sha256": case.image.sif_sha256,
    }
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
