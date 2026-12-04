"""Run the unchanged Harbor verifier in the existing fresh evaluator SIF."""
import json
from pathlib import Path
import re
import tempfile

from src.environment.apptainer_env import ApptainerEnvironment
from src.environment.repository_baseline import verify_swebench_evaluator_repository
from src.exceptions import CommandTimeoutError
from src.optimization.audit import optional_diagnostic
from src.swe_verified_pce.evaluator import SWEVerifiedEvaluatorOperationalError
from .dataset import task_file


class ProV2EvaluatorOperationalError(SWEVerifiedEvaluatorOperationalError):
    pass


# This frozen Harbor parser handles ✗ but misses Jest's ✕ failure marker.
_LEGACY_JEST_PARSER_SHA256 = "b9ab810bdad23626e75fd4e831e5cbb93656775b107904c147353b27eec1c2e2"
_JEST_FAILURE_MARKER = re.compile(r"^([ \t]+)✕(?=[ \t])", re.MULTILINE)
_OPERATIONAL_ERROR = re.compile(
    r"disk quota exceeded|no space left on device|permission denied|network is unreachable|"
    r"temporary failure (?:in name resolution|resolving)|could not resolve host|"
    r"proxyconnect|dial tcp|connection refused|i/o timeout|out of memory",
    re.IGNORECASE,
)


def _reparse_jest_failures(env, outputs: Path, required: set[str], *, timeout: int):
    """Reapply the frozen parser in the verifier container to a log copy."""
    try:
        stdout = (outputs / "run-script-stdout.txt").read_text(encoding="utf-8")
        stderr = (outputs / "run-script-stderr.txt").read_text(encoding="utf-8")
        normalized, changes = _JEST_FAILURE_MARKER.subn(r"\1✗", stderr)
        if not changes or _OPERATIONAL_ERROR.search(stdout + "\n" + stderr):
            return None
        (outputs / "jest-normalized-stderr.txt").write_text(normalized, encoding="utf-8")
        observation = env.execute(
            "python3 /tests/parser.py /logs/verifier/run-script-stdout.txt "
            "/logs/verifier/jest-normalized-stderr.txt /logs/verifier/jest-reparsed.json",
            timeout=timeout,
        )
        if observation.get("returncode") != 0:
            return None
        recovered = json.loads((outputs / "jest-reparsed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, CommandTimeoutError):
        return None

    tests = recovered.get("tests") if isinstance(recovered, dict) else None
    if not isinstance(tests, list) or any(
            not isinstance(test, dict) or not isinstance(test.get("name"), str)
            or not isinstance(test.get("status"), str) for test in tests):
        return None
    if not required.intersection(test["name"] for test in tests if test["status"] == "FAILED"):
        return None
    return recovered


def evaluate_pro_v2_apptainer(patch, case, *, snapshot, container, capacity_window,
        workdir, phase_workdir, command_timeout, evaluation_started_callback=None,
        result_callback=None, cleanup_error_callback=None, repository_baseline_dir=None,
        repository_prepared=False, copy_image_with_fakeroot=False):
    if workdir != case.working_directory:
        raise ValueError("Pro v2 evaluator workdir differs from its frozen Case")
    tests = {name: task_file(snapshot, case, name) for name in case.task_files if name.startswith("tests/")}
    evidence = Path(repository_baseline_dir or Path(phase_workdir).parent / "pro_v2_evaluator")
    evidence.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="pro-v2-eval-", dir=evidence))
    inputs, outputs = root / "inputs", root / "outputs"
    inputs.mkdir()
    outputs.mkdir()
    (inputs / "model.patch").write_text("" if patch is None else patch)
    env = None
    apply_observation = None
    observation = None

    def incomplete(reason, *, retry_disposition="retry_same_phase", **details):
        logs = {}
        for name in ("run-script-stdout.txt", "run-script-stderr.txt", "output.json", "reward.txt"):
            try:
                logs[name] = (outputs / name).read_text(errors="replace")
            except OSError:
                pass  # Preserve the original failure; logs do not create a second gate.
        raise ProV2EvaluatorOperationalError(reason, outcome_reason=reason,
            retry_disposition=retry_disposition, evidence={"evidence_dir": str(root),
                "code_patch_observation": apply_observation,
                "execution_observation": observation, "verifier_logs": logs, **details})

    if patch is not None and not patch.strip():
        incomplete("pro_v2_empty_generation", retry_disposition="retry_code")
    try:
        env = ApptainerEnvironment(image=case.image.requested_ref, cwd=workdir,
            sif_cache_dir=container.sif_cache_dir, capacity_window=capacity_window,
            timeout=None, writable_tmpfs=container.writable_tmpfs,
            login_shell=False,
            git_safe_directories=[workdir], host_workdir=phase_workdir,
            initialize_host_workdir=not repository_prepared, isolate_tmp=True,
            host_workdir_copy_fakeroot=copy_image_with_fakeroot,
            run_args=["--containall", "--no-mount", "cwd",
                "--bind", f"{inputs}:/pro-v2-input:ro",
                "--bind", f"{tests['tests/test.sh'].parent}:/tests:ro",
                "--bind", f"{outputs}:/logs/verifier"])
        verify_swebench_evaluator_repository(env, case.base_commit, phase="evaluate",
            evidence_dir=root / "repository_baseline", timeout=command_timeout)
        if patch is not None:
            # Same sequence as the pinned official PatchReplayAgent; the
            # submitted patch is never filtered, split again, or rewritten.
            apply_observation = env.execute(
                "git apply --verbose /pro-v2-input/model.patch "
                "|| git apply --3way /pro-v2-input/model.patch "
                "|| patch --fuzz=3 -p1 -i /pro-v2-input/model.patch",
                timeout=command_timeout)
            if apply_observation.get("returncode") in {126, 127}:
                incomplete("pro_v2_patch_command_not_executed")
            if apply_observation.get("returncode") != 0:
                incomplete("pro_v2_code_patch_not_applied", retry_disposition=(
                    "retry_code" if apply_observation.get("returncode") == 1 else "retry_same_phase"))
        if evaluation_started_callback:
            evaluation_started_callback()
        observation = env.execute("/bin/bash /tests/test.sh", timeout=None)
        if observation.get("returncode") in {126, 127}:
            incomplete("pro_v2_verifier_not_executed")
        try:
            reward = (outputs / "reward.txt").read_text().strip()
            parsed = json.loads((outputs / "output.json").read_text())
        except (OSError, ValueError) as exc:
            incomplete("pro_v2_verifier_evidence_missing", evidence_error=str(exc))
        tests = parsed.get("tests") if isinstance(parsed, dict) else None
        if (reward not in {"0", "1"} or not isinstance(tests, list)
                or any(not isinstance(test, dict) or not isinstance(test.get("name"), str)
                       or not isinstance(test.get("status"), str)
                       for test in tests)):
            incomplete("pro_v2_verifier_evidence_invalid", reward=reward, parsed_test_result=parsed)
        required = set(case.fail_to_pass + case.pass_to_pass)
        recovered = None
        if (patch is not None and reward == "0" and observation.get("returncode") == 1
                and case.task_files.get("tests/parser.py") == _LEGACY_JEST_PARSER_SHA256
                and required and not required.intersection(test["name"] for test in tests)):
            recovered = _reparse_jest_failures(env, outputs, required, timeout=command_timeout)
            if recovered is not None:
                parsed = recovered
                tests = parsed["tests"]
        if not required or not required.intersection(test["name"] for test in tests):
            incomplete("pro_v2_target_tests_not_observed", reward=reward, parsed_test_result=parsed)
        resolved = reward == "1"
        passed = {test["name"] for test in tests if test["status"] == "PASSED"}
        if resolved != (required <= passed) or observation.get("returncode") != (0 if resolved else 1):
            incomplete("pro_v2_verifier_reward_inconsistent", reward=reward, parsed_test_result=parsed)
        manifest = json.loads((Path(snapshot) / "manifest.json").read_text())
        result = {"status": "completed", "classification_policy": "pro_v2_official_harbor_v1",
            "terminal_kind": "pro_v2_tests_resolved" if resolved else "pro_v2_tests_unresolved",
            "task_outcome": "resolved" if resolved else "unresolved", "evaluator_resolved": resolved,
            "outcome_reason": "official_pro_v2_reward", "retry_disposition": "no_retry",
            "official_reward": int(reward), "parsed_test_result": parsed,
            "required_tests": list(case.fail_to_pass + case.pass_to_pass),
            "code_patch_applied": patch is not None, "test_patch_applied": True,
            "test_timed_out": False, "evaluation_mode": "base" if patch is None else "provided_patch",
            "official_task_bundle_revision": manifest["task_bundle_revision"],
            "code_patch_observation": apply_observation, "execution_observation": observation,
            "evidence_dir": str(root)}
        if recovered is not None:
            result["evaluator_recovery"] = {
                "method": "reparse_jest_failure_glyph",
                "frozen_parser_sha256": _LEGACY_JEST_PARSER_SHA256,
            }
        for field, name in (("raw_test_output", "run-script-stdout.txt"),
                            ("raw_test_stderr", "run-script-stderr.txt")):
            path = outputs / name
            result[field] = path.read_text(errors="replace") if path.is_file() else ""
        if result_callback:
            result_callback(result)
        return result
    finally:
        if env is not None:
            with optional_diagnostic("Pro v2 evaluator cleanup"):
                try:
                    env.cleanup()
                except Exception as exc:
                    if cleanup_error_callback:
                        cleanup_error_callback(exc)
                    else:
                        raise
