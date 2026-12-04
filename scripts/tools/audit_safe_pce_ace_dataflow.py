"""Read-only structural audit of a terminal repository Safe-PCE/ACE smoke.

This checks persisted evidence, not model comprehension or leakage semantics.
It calls no model, container, scheduler, or artifact writer. JSON goes to stdout.
"""
import argparse
import hashlib
import json
from pathlib import Path
import yaml

from src.agents.plan_agent import _extract_bounded_direct_plan
from src.optimization.agent_references import phase_references, decode_phase_output
from src.optimization.behavioral_hybrid_runtime import verify_hybrid_snapshot, validate_phase
from src.optimization.config import load_optimization_config
from src.optimization.safe_pce_execution import evaluation_directory_key, load_pce_config, pce_cases
from src.optimization.behavioral_hybrid import checker_projection
from src.optimization.safe_pce_learning import SafePCEBackend, outcome_score, _validate_learning_evidence
from src.optimization.pce_reflector_evidence import verify_pce_reflector_views


def _json(path):
    return json.loads(path.read_text())


def _rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _equal(actual, expected, boundary):
    if actual != expected:
        raise ValueError(f"dataflow mismatch: {boundary}")


def _within(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("audit reference escapes its evidence root")
    return path


def _audit_worker_evidence(root, output):
    """Compare evidence that actually exists; Agent failure is not an Eval."""
    batch = _within(root / "hpc_tasks/pce", output["fingerprint"])
    task = f'task_{output["task_index"]:04d}.json'
    worker = _json(batch / "outputs" / task)
    failed = output.get("pce_status") == "agent_failed"
    fields = ("instance_id", "pce_run_index", "plan", "plan_trajectory",
              "patch", "code_trajectory", "evaluator_result")
    fields += (("pce_status", "terminal_phase", "terminal_reason", "outcome_policy_version",
                "agent_failure_attempts", "last_worker_output") if failed
               else ("plan_sha256", "patch_sha256"))
    for key in fields:
        _equal(output[key], worker[key], f"worker -> physical: {key}")
    for key in ("test_patch", "test_patch_sha256", "code_rejections"):
        _equal(output.get(key), worker.get(key), f"worker -> physical: {key}")
    if failed:
        phase = output["terminal_phase"]
        _equal(output[phase + "_trajectory"], output["last_worker_output"]["failure_trajectory"],
               "last rejected trajectory -> learning")
        _equal(output["patch"], "", "no fabricated patch")
        if phase == "plan":
            _equal(output["plan"], "", "no fabricated Plan")
            _equal(output["code_trajectory"], [], "Coder not run")
            return
        checkpoints = batch / "checkpoints" / task.removesuffix(".json")
    else:
        checkpoints = _within(root, output["checkpoint_relative_path"])
        code = _json(checkpoints / "code.json")["payload"]
        evaluation = _json(checkpoints / "evaluate.json")["payload"]
        for field, expected in (("patch", code["patch"]), ("code_trajectory", code["trajectory"]),
                                ("evaluator_result", evaluation["evaluator_result"])):
            _equal(output[field], expected, "checkpoint -> output: " + field)
        for field in ("test_patch", "test_patch_sha256"):
            _equal(output.get(field), code.get(field), "checkpoint -> output: " + field)
    rejection_path = checkpoints / "code_rejections.json"
    if rejection_path.is_file():
        _equal(output.get("code_rejections"), _json(rejection_path)["rejections"], "rejected Code -> learning")
    plan = _json(checkpoints / "plan.json")["payload"]
    _equal(output["plan"], plan["plan"], "checkpoint -> output: plan")
    _equal(output["plan_trajectory"], plan["trajectory"], "checkpoint -> output: plan_trajectory")
    _equal(plan["plan_sha256"], hashlib.sha256(plan["plan"].encode()).hexdigest(), "Plan SHA-256")
    bounded, error = _extract_bounded_direct_plan(plan["raw_plan_submission"],
        start_marker="START_PLAN", end_marker="END_PLAN")
    _equal(error, None, "direct submission boundary")
    _equal(bounded, output["plan"], "terminal submission -> Plan")
    coder_inputs = [str(message.get("content", "")) for message in output["code_trajectory"]
                    if message.get("role") in {"system", "user"}]
    if (not failed or coder_inputs) and not any(output["plan"] in text for text in coder_inputs):
        raise ValueError("exact Plan absent from recorded Coder input")


def audit(config_path):
    config = load_optimization_config(config_path, require_api_keys=False)
    verify_hybrid_snapshot(config)
    backend = SafePCEBackend(config)
    if backend.mode not in {"swe_verified_pce", "swe_rpg_pce", "swe_bench_pro_v2_pce"}:
        raise ValueError("this checkpoint audit supports repository PCE datasets only")
    root = config.run_dir
    if _json(root / "controller_status.json")["status"] not in {"completed", "completed_with_warnings"}:
        raise ValueError("controller is not terminally complete")
    train = {row["instance_id"] for row in _rows(config.dataset_snapshot / "train.jsonl")}
    validation = {row["instance_id"] for row in _rows(config.dataset_snapshot / "validation.jsonl")}
    if train & validation:
        raise ValueError("overlapping splits")
    sources = {case.instance_id: case for case in pce_cases(backend.mode, backend.pce)}
    aggregate = _rows(root / "safe_pce_evaluations.jsonl")
    from src.optimization.pending_playbook_resume import load_training_replay
    replay = load_training_replay(config)
    original_runs = {}
    if replay is not None:
        baseline = yaml.safe_load(Path(config_path).read_text())["experiment_contract"]["engineering_baseline_config"]
        source_config = load_optimization_config(baseline, require_api_keys=False)
        source_root = root.resolve().parent / source_config.run_dir.name
        for row in [*replay["parent_rows"], *replay["validation"]]:
            for run in row["output"]["pce_runs"]:
                original_runs[hashlib.sha256(json.dumps(run, sort_keys=True).encode()).hexdigest()] = source_root
    # Physical observations already live in the authoritative replay records.
    # The separate index is an optional diagnostic export, not a second gate.
    physical = [run for row in aggregate for run in row["output"]["pce_runs"]]
    if not physical or not aggregate:
        raise ValueError("missing PCE evidence")
    texts = [config.initial_rules_path.read_text().strip()]
    texts.extend(candidate["rules"] for candidate in _json(root / "result.json")["candidates"])
    texts.extend(_json(path)["candidate"] for path in (root / "hybrid_proposals").glob("*.json")
                 if "candidate" in _json(path))
    artifacts = {hashlib.sha256(text.encode()).hexdigest(): json.loads(text) for text in texts}
    for row in physical:
        origin = original_runs.get(hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest(), root)
        _equal(row["status"], "scored", "physical completion")
        output = row["pce_output"]
        _validate_learning_evidence(output)
        _equal(row["score"], outcome_score(output, mode=backend.mode, instance_id=row["instance_id"]), "score")
        expected_split = train if row["split"] == "train" else validation
        if row["instance_id"] not in expected_split:
            raise ValueError("physical observation outside frozen split")
        artifact = artifacts[row["candidate_sha256"]]
        fixed_plan = config.search.ce_repetitions > 1
        repetitions = (config.search.ce_repetitions if fixed_plan else
                       config.search.train_case_repetitions if row["split"] == "train" else 1)
        effective_key = evaluation_directory_key(artifact, repetitions, fixed_plan=fixed_plan)
        _, effective = load_pce_config(origin / "pce_evaluations" / effective_key / "effective_pce.yaml")
        expected_inputs = [sources[row["instance_id"]].issue_description]
        if artifact["checklist"]:
            _equal(json.loads(effective.planning_rules), checker_projection(artifact), "candidate -> Planner projection")
            expected_inputs.append(effective.planning_rules)
        else:
            _equal(effective.planning_rules, "", "empty seed rules")
            _equal(effective.plan_instance_template, backend.pce.plan_instance_template, "empty seed instance template")
        for field in ("code_prompt", "code_instance_template", "plan_prompt"):
            _equal(getattr(effective, field), getattr(backend.pce, field), "fixed prompt: " + field)
        inputs = [str(message.get("content", "")) for message in output["plan_trajectory"]
                  if message.get("role") in {"system", "user"}]
        for expected in expected_inputs:
            if (inputs or output.get("terminal_phase") != "plan") and not any(expected in message for message in inputs):
                raise ValueError("task/artifact absent from recorded Planner input")
        _audit_worker_evidence(origin, output)
    for row in aggregate:
        runs = row["output"]["pce_runs"]
        fixed_plan = config.search.ce_repetitions > 1
        expected = (config.search.ce_repetitions if fixed_plan else
                    config.search.train_case_repetitions if row["split"] == "train" else 1)
        planner_failed = (fixed_plan and runs[0]["pce_output"].get("pce_status") == "agent_failed"
                          and runs[0]["pce_output"].get("terminal_phase") == "plan")
        _equal(len(runs), 1 if planner_failed else expected, "physical repetition count")
        if fixed_plan:
            _equal(row["gepa_score"], sum(run["score"] for run in runs), "GEPA CE count")
            for run in runs:
                _equal(run["pce_output"]["plan"], runs[0]["pce_output"]["plan"], "fixed Plan across CE")
        for run in runs:
            if run not in physical:
                raise ValueError("aggregate contains a modified or unrecorded physical result")
            for field in ("candidate_sha256", "instance_id", "split"):
                _equal(run[field], row[field], "aggregate identity: " + field)
        _equal(row["score"], sum(run["score"] for run in runs) / expected, "repetition mean")
    phases = {role: 0 for role in ("reflector", "curator", "refiner")}
    manual = []
    for role in phases:
        for path in sorted((root / "hpc_tasks" / f"hybrid_{role}").glob("*/outputs/task_*.json")):
            output = _json(path)
            if output.get("status") != "completed":
                raise ValueError(f"incomplete retained {role} output: {path}")
            payload = _json(path.parent.parent / "tasks" / path.name)["payload"]
            validate_phase(role, payload, output["agent_output"], config)
            projected, cases, items = phase_references(role, payload)
            attempts = path.parent.parent / "attempts" / path.stem
            matches = []
            for completion in sorted(attempts.glob("*/completion.json")):
                try:
                    resolved = decode_phase_output(role, _json(completion)["agent_output"], cases, items)
                except (ValueError, KeyError, TypeError):
                    continue
                if resolved == output["agent_output"]:
                    matches.append(completion)
            if not matches:
                raise ValueError(f"no matching raw completion: {path}")
            completion = matches[-1]
            _equal(decode_phase_output(role, _json(completion)["agent_output"], cases, items),
                   output["agent_output"], "raw completion -> canonical output")
            evidence = completion.parent / "inputs"
            manifest = _json(evidence / "manifest.json")
            for name in manifest["files"]:
                if not _within(evidence, name).is_file():
                    raise ValueError(f"missing staged evidence: {name}")
            if role in {"reflector", "curator"}:
                _equal(_json(evidence / "counted_playbook.json"), projected["parent"], "parent and counters -> Agent")
                records = [projected["record"]] if role == "reflector" else projected["records"]
                indexes = [_json(evidence / "record.json")] if role == "reflector" else _json(evidence / "records.json")
                _equal(len(indexes), len(records), "record count")
                for index, record in zip(indexes, records, strict=True):
                    restored = {key: _json(_within(evidence, file)) for key, file in index["fields"].items()}
                    _equal(restored, record, "lossless staged record")
                    if role == "reflector":
                        verify_pce_reflector_views(evidence, record, index)
                canonical = [payload["record"]] if role == "reflector" else payload["records"]
                for record in canonical:
                    if record["instance_id"] not in train or record["split"] != "train":
                        raise ValueError("non-training evidence supplied to learning")
                    source = sources[record["instance_id"]]
                    _equal(record["planner_input"], source.agent_projection(), "source -> decision-time input")
                    for run in record["pce_runs"]:
                        if run not in physical:
                            raise ValueError("learning record changed its raw PCE evidence")
            if role == "curator":
                if payload.get("history"):
                    _equal(_json(evidence / "rule_feedback_history.json"), payload["history"], "complete training history")
                _equal(_json(evidence / "case_reflections.json"), projected["reviews"], "complete reviews")
                index = _json(evidence / "reflection_index.json")
                _equal(len(index), len(projected["reviews"]), "reflection count")
                for entry, review in zip(index, projected["reviews"], strict=True):
                    restored = {key: value for key, value in entry.items() if key != "key_insights"}
                    restored["key_insights"] = [{key: value for key, value in insight.items() if key != "id"}
                                                for insight in entry["key_insights"]]
                    _equal(restored, review, "complete Ref -> required Cur index")
                if "reflection_index.json" not in manifest["required_files"]:
                    raise ValueError("complete Ref index is not required reading")
            if role == "refiner":
                _equal(_json(evidence / "draft.json"), projected["draft"], "complete draft -> Refiner")
            phases[role] += 1
            manual.append({"role": role, "completion": str(completion),
                           "required_files": manifest["required_files"]})
    if config.hybrid.learning_mode in {"codex_subagents", "codex_reflection"}:
        from src.optimization.coordinated_ace import verify_coordinator_evidence
        from src.optimization.safe_pce_reflection import verify_reflection_evidence
        from src.optimization.behavioral_hybrid_runtime import hybrid_limits
        role = "reflection" if config.hybrid.learning_mode == "codex_reflection" else "coordinator"
        response = "candidate_response.json" if role == "reflection" else "curator_response.json"
        verify = verify_reflection_evidence if role == "reflection" else verify_coordinator_evidence
        phases[role] = 0
        for path in sorted((root / f"hpc_tasks/hybrid_{role}").glob("*/outputs/task_*.json")):
            output = _json(path)
            payload = _json(path.parent.parent / "tasks" / path.name)["payload"]
            if output.get("status") != "completed":
                raise ValueError(f"incomplete {role} output")
            validate_phase(role, payload, output["agent_output"], config)
            attempts = path.parent.parent / "attempts" / path.stem
            candidates = [attempt for attempt in sorted(attempts.glob("attempt_*"))
                          if (attempt / response).is_file()]
            if role == "reflection":
                candidates = [attempt for attempt in candidates
                              if _json(attempt / response) == output["agent_output"]]
            if not candidates:
                raise ValueError(f"{role} raw completion is absent")
            verify(candidates[-1], payload, output["agent_output"], hybrid_limits(config))
            for record in payload["records"]:
                if record["instance_id"] not in train or record["split"] != "train":
                    raise ValueError(f"non-training {role} evidence")
                _equal(record["planner_input"], sources[record["instance_id"]].agent_projection(), f"source -> {role} input")
                if any(run not in physical for run in record["pce_runs"]):
                    raise ValueError(f"{role} changed PCE evidence")
            phases[role] += 1
            manual.append({"role": role, "attempt": str(candidates[-1]),
                           "scope": "Native delegation, child traces, autonomous reading and retained uncertainty"})
    if not (phases.get("coordinator") or phases.get("reflection")) and (not phases["reflector"] or not phases["curator"]):
        raise ValueError("learning phases missing")
    if config.hybrid.learning_mode != "codex_reflection":
        ledger = _json(root / "global_counter_ledger.json")
        for event in ledger["history"].values():
            if event["instance_id"] not in train:
                raise ValueError("non-training feedback entered the counter ledger")
    for name in ("gepa_state.bin", "gepa_resume_state.json", "result.json"):
        if not (root / name).is_file():
            raise ValueError(f"missing terminal authority: {name}")
    return {"structural_fidelity": "passed", "physical_records": len(physical),
            "aggregate_records": len(aggregate), "phases": phases,
            "manual_review_required": manual,
            "manual_scope": "Required-file tool reads/truncation recovery, rule application, source-access and evaluator-noise audit. Stored equality is not model comprehension or a leakage clearance."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.config), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
