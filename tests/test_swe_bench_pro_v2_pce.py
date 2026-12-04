"""Pro v2 contracts on the real shared PCE flow; no model/container/Slurm."""
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from src.pce_dataset import repository_pce_dataset
from src.swe_bench_pro_v2_pce.config import load_pro_v2_pce_config
from src.swe_bench_pro_v2_pce.dataset import prepare_snapshot, load_pro_v2_pce_cases, TASK_FILES, image_ref
from src.swe_bench_pro_v2_pce.evaluator import evaluate_pro_v2_apptainer, ProV2EvaluatorOperationalError
from src.optimization.safe_pce_learning import outcome_score, IncompletePCEEvaluation


def source(tmp_path, *, languages=("python", "python")):
    official = tmp_path / "official"
    rows, images = [], {}
    for index, language in enumerate(languages):
        identifier = f"instance_owner__repo-{index}"
        row = dict(instance_id=identifier, repo="owner/repo", base_commit="b" * 40,
            repo_language=language, problem_statement="Original task", requirements="Public requirements",
            interface="Public interface", patch="REFERENCE GOLD PATCH\n", test_patch="REFERENCE TEST PATCH\n",
            fail_to_pass='["target"]', pass_to_pass="['control']", selected_test_files_to_run='["test.py"]')
        rows.append(row)
        task = official / "v2/tasks" / identifier
        for name in TASK_FILES:
            path = task / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("controlled interface fixture\n")
        (task / "instruction.md").write_text("Exact original task\n\nPublic requirements\n")
        (task / "task.toml").write_text(f'[agent]\nnetwork_mode="no-network"\n[environment]\ndocker_image="{image_ref(identifier)}"\n')
        (task / "tests/config.json").write_text(json.dumps({key: row[key]
            for key in ("fail_to_pass", "pass_to_pass", "selected_test_files_to_run")}))
        (task / "tests/test_patch.patch").write_text(row["test_patch"])
        (task / "solution/gold_patch.diff").write_text(row["patch"])
        images[image_ref(identifier)] = dict(instance_id=identifier, expected_base_commit=row["base_commit"],
            base_commit_verified=True, status="audited", repository_path="/testbed" if index else "/app",
            sif_path=str(tmp_path / f"{index}.sif"), sif_sha256=str(index + 1) * 64, sif_bytes=1,
            provenance_strength="retrospective", oci_digest=None)
    subprocess.run(["git", "init", "-q", str(official)], check=True)
    subprocess.run(["git", "-C", str(official), "add", "."], check=True)
    subprocess.run(["git", "-C", str(official), "-c", "user.name=Fixture", "-c",
                    "user.email=fixture@example.invalid", "commit", "-qm", "controlled fixture"], check=True)
    revision = subprocess.check_output(["git", "-C", str(official), "rev-parse", "HEAD"], text=True).strip()
    parquet = tmp_path / "source.parquet"
    pq.write_table(pa.Table.from_pylist(rows), parquet)
    authority = tmp_path / "authority.json"
    authority.write_text(json.dumps(dict(dataset="ScaleAI/SWE-bench_Pro", dataset_version="v2",
        revision="c" * 40, source_parquet_sha256=hashlib.sha256(parquet.read_bytes()).hexdigest())))
    manifest = tmp_path / "images.json"
    manifest.write_text(json.dumps(dict(records=images)))
    snapshot = tmp_path / "snapshot"
    prepare_snapshot(parquet=parquet, source_manifest=authority, official_checkout=official,
        official_revision=revision, image_manifest=manifest, destination=snapshot,
        instance_ids=[row["instance_id"] for row in rows])
    return snapshot, snapshot / "images.json", official, rows


def configuration(tmp_path, **source_options):
    snapshot, images, official, rows = source(tmp_path, **source_options)
    path = tmp_path / "pce.yaml"
    model = {"model": "pce-fixture", "api_base": "https://example.invalid", "thinking": "disabled"}
    raw = {
        "mode": "swe_bench_pro_v2_pce",
        "paths": {
            "dataset_snapshot": str(snapshot),
            "image_manifest": str(images),
            "selection_manifest": str(snapshot / "selection.json"),
            "run_dir": str(tmp_path / "run"),
            "plan_prompt_source_config": "configs/prompts/swe_verified_safe_pce_planner_v6_anchor_ablation_20260913.yaml",
            "code_prompt_source_config": "configs/prompts/safe_pce_code_split_v1.yaml",
        },
        "prompts": {},
        "plan": {**model, "temperature": 1.0, "submission_protocol": "direct_human_markdown_v5"},
        "code": {**model, "submission_protocol": "split_code_test_v1"},
        "docker": {"workdir": "/app"},
        "container": {"sif_cache_dir": str(tmp_path / "sif-cache"), "network_disabled": True},
        "hpc": {"submit": False, "worker_config_path": str(path)},
        "evaluator": {"slurm_timeout_outcome": "unknown"},
    }
    path.write_text(yaml.safe_dump(raw))
    return load_pro_v2_pce_config(path, require_api_keys=False), official, rows


@pytest.mark.parametrize("base_state", ["failed", "missing", "operationally_incomplete"])
@pytest.mark.parametrize(("use_node_tmp", "copy_fakeroot"), [(False, False), (True, False), (True, True)])
def test_shared_calibration_binds_pro_v2_and_keeps_base_gold_independent(
        tmp_path, monkeypatch, base_state, use_node_tmp, copy_fakeroot):
    from scripts.tools.verify_swe_rpg_evaluator import verify
    from src.swe_bench_pro_v2_pce.runner import SWEProV2PCERunner
    config, _, rows = configuration(tmp_path)
    raw = yaml.safe_load(config.config_path.read_text())
    raw.setdefault("execution", {})["calibration_use_node_tmp"] = use_node_tmp
    raw["execution"]["calibration_copy_image_with_fakeroot"] = copy_fakeroot
    config.config_path.write_text(yaml.safe_dump(raw, sort_keys=False))
    monkeypatch.setattr("scripts.tools.verify_swe_rpg_evaluator.configure_docker_capacity", lambda *a, **k: None)
    monkeypatch.setattr(SWEProV2PCERunner, "_verify_sif", lambda *a: None)
    seen = []
    def evaluator(patch, case, **kwargs):
        assert kwargs.get("copy_image_with_fakeroot", False) is copy_fakeroot
        seen.append((patch, kwargs["phase_workdir"]))
        if patch is None and base_state == "operationally_incomplete":
            raise ProV2EvaluatorOperationalError("controlled missing verifier evidence")
        tests = [{"name": "control", "status": "PASSED"}]
        if patch is not None or base_state == "failed":
            tests.append({"name": "target", "status": "FAILED" if patch is None else "PASSED"})
        result = {"status": "completed", "evaluator_resolved": patch is not None,
                  "parsed_test_result": {"tests": tests}}
        kwargs["result_callback"](result)
        return result
    original = SWEProV2PCERunner.__init__
    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.evaluator = evaluator
    monkeypatch.setattr(SWEProV2PCERunner, "__init__", init)
    monkeypatch.setattr(SWEProV2PCERunner, "run", lambda *a: pytest.fail("calibration called an Agent"))
    report = verify(config_path=config.config_path, instance_id=rows[0]["instance_id"],
                    output_dir=tmp_path / "calibration")
    assert report["passed"] is (base_state == "failed")
    assert report["model_calls"] == 0 and report["purpose"] == "official_pro_v2_base_gold_calibration_only"
    assert [entry[0] for entry in seen] == [None, rows[0]["patch"]]
    assert seen[0][1] != seen[1][1] and not any(entry[1].exists() for entry in seen)
    workspace_root = Path("/tmp") if use_node_tmp else tmp_path / "calibration"
    assert all(path.is_relative_to(workspace_root) for _, path in seen)
    assert (tmp_path / "calibration" / "gold" / "result.json").is_file()


def test_shared_runtime_preparation_binds_pro_v2_and_submits_whole_wave(tmp_path, monkeypatch):
    from scripts.tools import prepare_swe_rpg_runtime as preparation
    from src.exceptions import ControllerYield
    config, _, rows = configuration(tmp_path)
    report = preparation.coordinate(config.config_path)
    script = Path(report["script"]).read_text()
    assert report["tasks"] == 2 and report["model_calls"] == 0
    assert "#SBATCH --array=0,1\n" in script
    assert "scripts.tools.prepare_swe_rpg_runtime" in script
    assert 'source "${ENV_FILE}"' not in script
    def run(self, **kwargs):
        assert len(kwargs["tasks"]) == 2
        assert all(json.loads(task.manifest_path.read_text())["role"] == "pro_v2_runtime_preparation"
                   for task in kwargs["tasks"])
        raise ControllerYield(batch_dir=report["batch_dir"], job_id="calibration-test", reason="waiting")
    monkeypatch.setattr(preparation.SlurmTaskBatch, "run", run)
    assert preparation.coordinate(config.config_path, submit=True)["job_id"] == "calibration-test"


def test_original_source_and_safe_projection_round_trip(tmp_path):
    config, official, rows = configuration(tmp_path)
    dataset = repository_pce_dataset(config.mode)
    cases, manifest, _ = dataset.load_cases(config.dataset_snapshot, config.image_manifest)
    assert len(cases) == len(rows) == 2 and manifest["dataset_version"] == "v2"
    for case, row in zip(cases, rows):
        assert case.source_row == row
        assert case.issue_description == (official / "v2/tasks" / case.instance_id / "instruction.md").read_text()
        projection = json.dumps(case.agent_projection())
        assert "REFERENCE" not in projection and "test_patch" not in projection
        assert dataset.case_from_dict(case.to_dict()) == case
        for name in TASK_FILES:
            assert (config.dataset_snapshot / "tasks" / case.instance_id / name).read_bytes() == (
                official / "v2/tasks" / case.instance_id / name).read_bytes()
    assert config.plan.temperature == 1 and config.plan.thinking == "disabled"
    assert config.agent_backends == {} and config.hpc.max_running_array_tasks == 0


@pytest.mark.parametrize("corruption", ["asset", "v1", "image", "network"])
def test_frozen_input_errors_are_not_silently_adopted(tmp_path, corruption):
    config, _, _ = configuration(tmp_path)
    if corruption == "network":
        raw = yaml.safe_load(config.config_path.read_text());raw["container"]["network_disabled"] = False
        config.config_path.write_text(yaml.safe_dump(raw))
        with pytest.raises(ValueError, match="offline"):
            load_pro_v2_pce_config(config.config_path, require_api_keys=False)
        return
    if corruption == "asset":
        (config.dataset_snapshot / "tasks/instance_owner__repo-0/tests/test.sh").write_text("modified")
    else:
        path = config.dataset_snapshot / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["dataset_version" if corruption == "v1" else "image_manifest_sha256"] = "v1" if corruption == "v1" else "0" * 64
        path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        load_pro_v2_pce_cases(config.dataset_snapshot, config.image_manifest)


def environment(monkeypatch, *, failure=None, jest_stderr=None, jest_reparsed=None):
    observed = {"commands": [], "verifier_outputs": []}
    class Environment:
        def __init__(self, **kwargs):
            observed.update(kwargs)
            binds = [kwargs["run_args"][i + 1] for i, arg in enumerate(kwargs["run_args"]) if arg == "--bind"]
            self.input = Path(next(value.split(":")[0] for value in binds if ":/pro-v2-input:" in value))
            self.output = Path(next(value.split(":")[0] for value in binds if value.endswith(":/logs/verifier")))
            observed["verifier_outputs"].append(self.output)
        def execute(self, command, timeout=None):
            observed["commands"].append(command)
            if command.startswith("git apply"):
                observed["submitted_patch"] = (self.input / "model.patch").read_text()
                return {"returncode": 1 if failure == "patch" else 2 if failure == "patch_trouble" else 0,
                        "output": "exact patch observation"}
            if command.startswith("python3 /tests/parser.py "):
                assert (self.output / "jest-normalized-stderr.txt").read_text() == jest_stderr.replace("✕", "✗")
                if jest_reparsed is None:
                    return {"returncode": 1}
                (self.output / "jest-reparsed.json").write_text(json.dumps({"tests": jest_reparsed}))
                return {"returncode": 0}
            assert command == "/bin/bash /tests/test.sh" and timeout is None
            result_kind = failure(observed["submitted_patch"]) if callable(failure) else failure
            tests = [{"name": "target", "status": "FAILED" if result_kind == "unresolved" else "PASSED"},
                     {"name": "control", "status": "PASSED"}]
            reward = "0" if result_kind == "unresolved" else "1"
            if result_kind == "missing_tests": tests = []
            if result_kind == "jest_unparsed": tests, reward = [], "0"
            if result_kind == "wrong_reward": reward = "0"
            if result_kind != "missing_result":
                (self.output / "output.json").write_text(json.dumps({"tests": tests}))
            (self.output / "reward.txt").write_text(reward + "\n")
            (self.output / "run-script-stdout.txt").write_text("EXACT TEST LOG\n")
            if jest_stderr is not None:
                (self.output / "run-script-stderr.txt").write_text(jest_stderr)
            return {"returncode": 1 if reward == "0" else 0, "output": "original verifier observation"}
        def cleanup(self): observed["cleaned"] = True
    monkeypatch.setattr("src.swe_bench_pro_v2_pce.evaluator.ApptainerEnvironment", Environment)
    monkeypatch.setattr("src.swe_bench_pro_v2_pce.evaluator.verify_swebench_evaluator_repository", lambda *a, **k: {})
    return observed


@pytest.mark.parametrize("failure", [None, "unresolved", "patch", "patch_trouble", "missing_tests", "missing_result", "wrong_reward"])
def test_official_verifier_contract_and_incomplete_evidence(tmp_path, monkeypatch, failure):
    config, _, _ = configuration(tmp_path)
    case = load_pro_v2_pce_cases(config.dataset_snapshot, config.image_manifest)[0][0]
    observed = environment(monkeypatch, failure=failure)
    kwargs = dict(snapshot=config.dataset_snapshot, container=config.container, capacity_window=None,
        workdir=case.working_directory, phase_workdir=tmp_path / "eval", command_timeout=30)
    if failure in {"patch", "patch_trouble", "missing_tests", "missing_result", "wrong_reward"}:
        with pytest.raises(ProV2EvaluatorOperationalError) as caught:
            evaluate_pro_v2_apptainer("Exact Agent patch\n\n", case, **kwargs)
        assert caught.value.retry_disposition == ("retry_code" if failure == "patch" else "retry_same_phase")
    else:
        result = evaluate_pro_v2_apptainer("Exact Agent patch\n\n", case, **kwargs)
        output = dict(status="completed", pce_status="completed", evaluator_result=result)
        assert outcome_score(output, mode=config.mode, instance_id=case.instance_id) == float(failure is None)
        assert result["raw_test_output"] == "EXACT TEST LOG\n"
        result["parsed_test_result"] = {"tests": [{"name": "unrelated", "status": "PASSED"}]}
        with pytest.raises(IncompletePCEEvaluation): outcome_score(output, mode=config.mode, instance_id=case.instance_id)
        result.pop("parsed_test_result")
        with pytest.raises(IncompletePCEEvaluation): outcome_score(output, mode=config.mode, instance_id=case.instance_id)
    assert observed["login_shell"] is False
    assert observed["submitted_patch"] == "Exact Agent patch\n\n"
    assert observed["cleaned"] and observed["isolate_tmp"]
    assert observed["initialize_host_workdir"] is True
    assert not any("solution" in str(value) for value in observed["run_args"])


@pytest.mark.parametrize(("name", "suffix", "known_parser", "parser_called"), [
    ("target", "", True, True),
    ("unrelated", "", True, True),
    (None, "", True, True),
    ("target", "Error: no space left on device\n", True, False),
    ("target", "", False, False),
])
def test_recovers_missing_jest_evidence_only_for_observed_target_failures(
        tmp_path, monkeypatch, name, suffix, known_parser, parser_called):
    config, _, _ = configuration(tmp_path)
    case = load_pro_v2_pce_cases(config.dataset_snapshot, config.image_manifest)[0][0]
    if known_parser:
        monkeypatch.setattr("src.swe_bench_pro_v2_pce.evaluator._LEGACY_JEST_PARSER_SHA256",
                            case.task_files["tests/parser.py"])
    stderr = "FAIL src/useLink.test.ts\n    ✕ target (7 ms)\n" + suffix
    parsed = [{"name": name, "status": "FAILED"}] if name else None
    observed = environment(monkeypatch, failure="jest_unparsed", jest_stderr=stderr, jest_reparsed=parsed)
    kwargs = dict(snapshot=config.dataset_snapshot, container=config.container, capacity_window=None,
                  workdir=case.working_directory, phase_workdir=tmp_path / "eval", command_timeout=30)
    if name == "target" and not suffix and known_parser:
        result = evaluate_pro_v2_apptainer("Exact Agent patch\n", case, **kwargs)
        output = dict(status="completed", pce_status="completed", evaluator_result=result)
        assert outcome_score(output, mode=config.mode, instance_id=case.instance_id) == 0
        assert result["evaluator_recovery"]["frozen_parser_sha256"] == case.task_files["tests/parser.py"]
        assert result["raw_test_stderr"] == stderr
    else:
        with pytest.raises(ProV2EvaluatorOperationalError, match="pro_v2_target_tests_not_observed"):
            evaluate_pro_v2_apptainer("Exact Agent patch\n", case, **kwargs)
    assert any(command.startswith("python3 /tests/parser.py ") for command in observed["commands"]) == parser_called
    original = observed["verifier_outputs"][0]
    assert (original / "run-script-stderr.txt").read_text() == stderr
    assert json.loads((original / "output.json").read_text()) == {"tests": []}


def test_shared_worker_pce_dataflow_retains_split_patches_and_resumes(tmp_path, monkeypatch):
    from src.optimization.safe_pce_execution import execute_pce
    from src.swe_bench_pro_v2_pce.runner import SWEProV2PCERunner
    config, _, _ = configuration(tmp_path)
    cases = load_pro_v2_pce_cases(config.dataset_snapshot, config.image_manifest)[0][:1]
    observed = environment(monkeypatch)
    calls = []
    plan, code, diagnostic = "  Original Plan\n\n", "Original code patch\n", "Diagnostic test patch\n"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only")
    monkeypatch.setattr(SWEProV2PCERunner, "_verify_sif", lambda *a: None)
    monkeypatch.setattr(SWEProV2PCERunner, "_ensure_repository_history", lambda *a: (tmp_path / "history.bundle", {}))
    monkeypatch.setattr(SWEProV2PCERunner, "_restore_agent_repository", lambda *a, **k: None)
    monkeypatch.setattr(SWEProV2PCERunner, "_environment", lambda *a, **k: SimpleNamespace(
        execute=lambda *a, **k: {"returncode": 0, "output": ""}, cleanup=lambda: None))
    planner_trace = "START_PLAN\n" + plan + "END_PLAN"
    def planner(*a, **k): calls.append("plan");return plan, [{"role": "assistant", "content": planner_trace}]
    def coder(*a, **k): calls.append("code");return {"code_patch": code, "test_patch": diagnostic}, [{"role": "assistant", "content": "Exact Coder trace"}]
    monkeypatch.setattr("src.swe_verified_pce.runner.plan_agent.run", planner)
    monkeypatch.setattr("src.swe_verified_pce.runner.code_agent.run", coder)
    result = execute_pce(config, config.mode, cases, backend="local")[0]
    assert result["status"] == "completed" and result["mode"] == config.mode, result
    assert (result["plan"], result["patch"], result["test_patch"]) == (plan, code, diagnostic)
    assert result["plan_trajectory"][0]["content"] == planner_trace
    assert result["code_trajectory"][0]["content"] == "Exact Coder trace"
    assert observed["submitted_patch"] == code
    assert outcome_score(result, mode=config.mode, instance_id=cases[0].instance_id) == 1
    assert execute_pce(config, config.mode, cases, backend="local")[0] == result
    assert calls == ["plan", "code"]


def test_shared_controller_uses_registered_dataset_and_existing_resume(tmp_path, monkeypatch):
    from src.exceptions import ControllerYield
    from src.swe_verified_pce.controller import run_swe_verified_pce
    from src.swe_verified_pce.hpc_executor import SWEVerifiedPCEHPCExecutor
    config, _, _ = configuration(tmp_path)
    dataset = repository_pce_dataset(config.mode)
    seen = []
    def evaluate(self, cases):
        seen.append((self.dataset.mode, [case.instance_id for case in cases]))
        if len(seen) == 1:
            raise ControllerYield(batch_dir="existing-batch", job_id="synthetic-array", reason="submitted")
        return [dict(status="completed", instance_id=case.instance_id,
                     evaluator_result={"task_outcome": "resolved", "outcome_reason": "official_pro_v2_reward"})
                for case in cases]
    monkeypatch.setattr(SWEVerifiedPCEHPCExecutor, "evaluate", evaluate)
    assert run_swe_verified_pce(config, dataset=dataset) is None
    manifest = (config.run_dir / "run_manifest.json").read_bytes()
    status = json.loads((config.run_dir / "controller_status.json").read_text())
    assert status["mode"] == config.mode and status["status"] == "yielded"
    result = run_swe_verified_pce(config, dataset=dataset)
    assert result["mode"] == config.mode and result["completed_instances"] == 2
    assert result["status"] == "completed" and seen[0] == seen[1]
    assert (config.run_dir / "run_manifest.json").read_bytes() == manifest


@pytest.mark.parametrize(("empty_seed", "node_local"), [(False, False), (True, False), (True, True)])
def test_gepa_pro_v2_prepares_and_scores_three_ce_from_one_plan(tmp_path, monkeypatch, empty_seed, node_local):
    from src.optimization.behavioral_hybrid_runtime import hybrid_limits, run_hybrid_optimization
    from src.optimization.config import load_optimization_config
    from src.optimization.safe_pce_execution import materialize_pce_config
    from src.optimization.safe_pce_learning import SafePCEBackend, SafePCEGEPAAdapter
    from src.optimization.safe_pce_preparation import prepare
    from src.optimization.safe_pce_reflection import write_reflection_evidence
    from src.swe_bench_pro_v2_pce.runner import SWEProV2PCERunner

    pce, _, rows = configuration(tmp_path, languages=("python", "go"))
    if node_local:
        pce_raw = yaml.safe_load(pce.config_path.read_text())
        pce_raw.setdefault("execution", {}).update(workspace_preparation="inline", node_local_workspaces=True)
        pce.config_path.write_text(yaml.safe_dump(pce_raw))
    seed = {"schema_version": 1, "checklist": [
        {"id": "plan-00001", "condition": "Is the Plan missing a verification step?",
         "guide": "Add a check for the affected behavior."},
    ]}
    seed_path = tmp_path / "seed.json"
    seed_path.write_text(json.dumps({"schema_version": 1, "checklist": []} if empty_seed else seed, indent=2))
    raw = {
        "execution": {"backend": "local"},
        "container": {"runtime": "none"},
        "hpc": {"submit": False},
        "reflection": {"model": "fixture-model", "api_base": "https://example.invalid",
                       "api_key_env": "FIXTURE_API_KEY"},
        "search": {"max_metric_calls": 5, "skip_perfect_score": False},
        "hybrid": {"enabled": True, "learning_mode": "codex_reflection",
                   "prompt_bundle": "configs/prompts/safe_pce_reflection_v1.yaml",
                   "evidence_sif_cache_dir": str(tmp_path / "sif-cache"),
                   "curator_model": {"executor": "codex_cli"}},
    }
    learning = tmp_path / "baseline.yaml"
    learning.write_text(yaml.safe_dump(raw))
    output = prepare(learning_config=learning, pce_config=pce.config_path,
        selection={"train": [rows[0]["instance_id"]], "validation": [rows[1]["instance_id"]]},
        snapshot=tmp_path / "learning-data", run_dir=tmp_path / "learning-run",
        output_config=tmp_path / "prepared.yaml", max_iterations=1, ce_repetitions=3,
        initial_guideline=seed_path, min_proposals=0 if empty_seed else None)
    config = load_optimization_config(output, require_api_keys=False)
    backend = SafePCEBackend(config)
    train, validation = backend.load_snapshot()
    assert validation[0].source.source_row["repo_language"] == "go"
    assert Path(config.hybrid.prompt_bundle).resolve() == Path(raw["hybrid"]["prompt_bundle"]).resolve()
    assert config.initial_rules_path.resolve() == seed_path.resolve()
    assert config.search.min_proposals == (0 if empty_seed else 1)
    assert config.search.reflection_minibatch_size == 1
    assert config.search.projection_metric_calls == 4
    assert yaml.safe_load(output.read_text())["experiment_contract"]["ce_observations_upper_bound"] == 12

    plan = "  Original Plan\n\n"
    observed = environment(monkeypatch, failure=lambda patch: "unresolved" if patch.endswith("-2\n") else None)
    planner_calls, code_calls, code_dirs, plan_dirs = [], [], [], []
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only")
    monkeypatch.setattr(SWEProV2PCERunner, "_verify_sif", lambda *a: None)
    monkeypatch.setattr(SWEProV2PCERunner, "_ensure_repository_history", lambda *a: (tmp_path / "history.bundle", {}))
    monkeypatch.setattr(SWEProV2PCERunner, "_restore_agent_repository", lambda *a, **k: None)

    def phase_environment(self, case, *, phase, host_workdir, **kwargs):
        if phase == "code":
            code_dirs.append(host_workdir)
        if phase == "plan":
            plan_dirs.append(host_workdir)
        return SimpleNamespace(execute=lambda *a, **k: {"returncode": 0, "output": ""}, cleanup=lambda: None)

    def planner(*args, **kwargs):
        planner_calls.append(plan)
        return plan, [{"role": "assistant", "content": f"START_PLAN\n{plan}END_PLAN"}]

    def coder(code_config, received_plan, *args, **kwargs):
        assert received_plan == plan
        code_calls.append(received_plan)
        return {"code_patch": f"Original patch-{len(code_calls)}\n", "test_patch": "Diagnostic test patch\n"}, []

    monkeypatch.setattr(SWEProV2PCERunner, "_environment", phase_environment)
    monkeypatch.setattr("src.swe_verified_pce.runner.plan_agent.run", planner)
    monkeypatch.setattr("src.swe_verified_pce.runner.code_agent.run", coder)

    candidate = {"rules": config.initial_rules_path.read_text().strip()}
    seed_digest = hashlib.sha256(candidate["rules"].encode()).hexdigest()
    adapter = SafePCEGEPAAdapter(backend.evaluate, limits=hybrid_limits(config),
                                 ce_repetitions=3, run_dir=config.run_dir,
                                 allow_empty_seed=empty_seed, seed_rules_sha256=seed_digest)
    if empty_seed:
        effective = materialize_pce_config(backend.pce, json.loads(candidate["rules"]), tmp_path / "empty-effective")
        assert effective.plan_prompt == pce.plan_prompt
        assert effective.plan_instance_template == backend.pce.plan_instance_template
        assert "<planning_artifact>" not in effective.plan_instance_template
        assert effective.planning_rules == ""
        assert adapter.evaluate(train, {"rules": json.dumps(json.loads(candidate["rules"]))}).scores == [-100]
    batch = adapter.evaluate(train, candidate, capture_traces=True)
    assert batch.scores == [2]
    assert batch.outputs[0]["score"] == pytest.approx(2 / 3)
    assert batch.outputs[0]["ce_summary"] == {"planned": 3, "observed": 3, "resolved": 2}
    runs = [run["pce_output"] for run in batch.outputs[0]["pce_runs"]]
    assert [run["pce_run_index"] for run in runs] == [1, 2, 3]
    assert {run["plan_sha256"] for run in runs} == {hashlib.sha256(plan.encode()).hexdigest()}
    assert len({run["patch_sha256"] for run in runs}) == 3
    assert len(planner_calls) == 1 and len(code_calls) == 3
    assert len(set(code_dirs)) == len(set(observed["verifier_outputs"])) == 3
    if node_local:
        for workdir in plan_dirs + code_dirs:
            relative = workdir.relative_to("/tmp")
            assert relative.parts[0].startswith("vibe-pro-v2-pce-")
            assert not (Path("/tmp") / relative.parts[0]).exists()
        assert all(output.is_relative_to(config.run_dir) for output in observed["verifier_outputs"])
    assert adapter.evaluate(train, candidate, capture_traces=True) == batch
    assert len(planner_calls) == 1 and len(code_calls) == 3

    records = adapter.make_reflective_dataset(candidate, batch, ["rules"])["rules"]
    assert "retrospective_diagnostics" not in records[0]
    evidence = tmp_path / "reflection"
    write_reflection_evidence(evidence, {"parent": json.loads(candidate["rules"]), "records": records},
                              hybrid_limits(config))
    views = json.loads((evidence / "records.json").read_text())[0]["pce_evidence"]["runs"]
    assert len({view["plan"] for view in views}) == 1
    assert len({view["patch"] for view in views}) == 3

    val = adapter.evaluate(validation, candidate)
    assert val.scores == [3] and val.trajectories is None
    assert len(planner_calls) == 2 and len(code_calls) == 6
    assert backend.seed_replay(validation, candidate["rules"])[validation[0].instance_id][1] == 3

    class Reflection:
        def call(self, role, payload):
            assert role == "reflection"
            assert [record["instance_id"] for record in payload["records"]] == [train[0].instance_id]
            assert payload["records"][0]["ce_summary"]["resolved"] == 2
            assert payload["parent"] == json.loads(candidate["rules"])
            proposal_item = {**seed["checklist"][0],
                             "guide": "Check the documented input boundaries and verify each supported form."}
            return {**seed, "checklist": [proposal_item]}, []

    result = run_hybrid_optimization(config, phase_executor=Reflection(), evaluation_backend=backend)
    assert len(result.candidates) == 2
    assert result.val_aggregate_scores == [3, 3]
    metrics = json.loads((config.run_dir / "safe_pce_candidate_metrics.json").read_text())
    assert [row["validation_score"] for row in metrics] == [1, 1]
    assert all(row["mixed_ce_tasks"] == 0 and row["ce_tasks"] == 1 for row in metrics)
    assert len(planner_calls) == 4 and len(code_calls) == 12
