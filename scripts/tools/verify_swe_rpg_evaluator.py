"""One-case no-Agent Base/Gold calibration (historical RPG CLI retained).

Run only with explicit compute authorization via the existing HPC submit tools.
This is a diagnostic entry, not a scheduler, dataset cleaner or PCE controller.
"""
import argparse
import json
from pathlib import Path
import tempfile
import yaml

from src.environment.docker_env import configure_docker_capacity
from src.optimization.hpc.task_batch import atomic_json
from src.swe_rpg_pce.config import load_swe_rpg_pce_config
from src.swe_rpg_pce.dataset import load_swe_rpg_pce_cases
from src.swe_rpg_pce.runner import SWERPGPCERunner


def verify(*, config_path, instance_id, output_dir):
    raw = yaml.safe_load(Path(config_path).read_text())
    mode = raw["mode"]
    use_node_tmp = raw.get("execution", {}).get("calibration_use_node_tmp", False)
    copy_fakeroot = raw.get("execution", {}).get("calibration_copy_image_with_fakeroot", False)
    if type(use_node_tmp) is not bool:
        raise ValueError("execution.calibration_use_node_tmp must be a boolean")
    if type(copy_fakeroot) is not bool or (copy_fakeroot and mode != "swe_bench_pro_v2_pce"):
        raise ValueError("calibration_copy_image_with_fakeroot requires a boolean and Pro v2 for opt-in")
    if mode == "swe_rpg_pce":
        config = load_swe_rpg_pce_config(config_path, require_api_keys=False)
        load_cases, runner_class = load_swe_rpg_pce_cases, SWERPGPCERunner
    elif mode in {"swe_bench_pro_v2_pce", "swe_live_pce"}:
        from src.pce_dataset import repository_pce_dataset
        dataset = repository_pce_dataset(mode)
        config = dataset.load_config(config_path, require_api_keys=False)
        load_cases, runner_class = dataset.load_cases, dataset.runner_class
    else:
        raise ValueError("Base/Gold calibration is not bound for this dataset")
    cases = {case.instance_id: case for case in load_cases(config.dataset_snapshot, config.image_manifest)[0]}
    if instance_id not in cases or (config.instance_ids and instance_id not in config.instance_ids):
        raise ValueError("calibration task is outside the frozen selection")
    output_dir = Path(output_dir)
    if (output_dir / "report.json").exists():
        raise ValueError("calibration output already exists; use a fresh diagnostic identity")
    output_dir.mkdir(parents=True, exist_ok=True)
    case = cases[instance_id]
    capacity = configure_docker_capacity(config.docker, max_concurrent=1, enable_docker_maintenance=False)
    runner = runner_class(config, capacity, checkpoint_dir=output_dir / "unused_checkpoints",
        checkpoint_identity="evaluator_calibration_only", attempt_dir=output_dir / "verification")
    runner._verify_sif(case)
    results = {}
    copy_options = {"copy_image_with_fakeroot": True} if copy_fakeroot else {}
    for name, patch in (("base", None), ("gold", case.gold_patch)):
        evidence = output_dir / name
        evidence.mkdir()
        try:
            with tempfile.TemporaryDirectory(
                    prefix="vibe-calibration-" if use_node_tmp else "workspace-",
                    dir=Path("/tmp") if use_node_tmp else evidence) as temporary:
                result = runner.evaluator(patch, case, container=config.container, capacity_window=capacity,
                    workdir=case.working_directory, phase_workdir=Path(temporary) / "repository",
                    repository_baseline_dir=evidence / "evidence", command_timeout=config.plan.timeout,
                    result_callback=lambda value, path=evidence / "result.json": atomic_json(path, value),
                    **copy_options)
            results[name] = result
        except Exception as exc:
            results[name] = {"status": "operationally_incomplete", "error_type": type(exc).__name__,
                "error": str(exc), "evidence": getattr(exc, "evidence", {})}
            atomic_json(evidence / "failure.json", results[name])
    base, gold = results["base"], results["gold"]
    if mode == "swe_bench_pro_v2_pce":
        statuses = {test["name"]: test["status"]
                    for test in base.get("parsed_test_result", {}).get("tests", [])}
        f2p = {"failure": [name for name in case.fail_to_pass if statuses.get(name) in {"FAILED", "ERROR"}],
               "skipped": [name for name in case.fail_to_pass if statuses.get(name) == "SKIPPED"],
               "missing": [name for name in case.fail_to_pass if name not in statuses]}
    elif mode == "swe_live_pce":
        f2p = base.get("live_report", {}).get("FAIL_TO_PASS", {})
    else:
        f2p = base.get("rpg_report", {}).get("FAIL_TO_PASS", {})
    nonpassing = bool(f2p.get("failure")) if mode == "swe_bench_pro_v2_pce" else any(
        f2p.get(key) for key in ("failure", "skipped", "missing"))
    if mode == "swe_live_pce":
        nonpassing = base.get("evaluator_resolved") is False
    purpose = {"swe_rpg_pce": "official_rpg_base_gold_calibration_only",
               "swe_bench_pro_v2_pce": "official_pro_v2_base_gold_calibration_only",
               "swe_live_pce": "official_live_base_gold_calibration_only"}[mode]
    report = {"schema_version": 1, "instance_id": instance_id, "model_calls": 0,
        "purpose": purpose, "working_directory": case.working_directory,
        "sif_sha256": case.image.sif_sha256,
        **({"workspace_storage": "node_tmp"} if use_node_tmp else {}),
        **({"workspace_source_copy": "container_fakeroot"} if copy_fakeroot else {}),
        "passed": base.get("evaluator_resolved") is False and gold.get("evaluator_resolved") is True and nonpassing,
        "base_explicit_f2p_failure": bool(f2p.get("failure")), "results": results}
    atomic_json(output_dir / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--instance-id", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = verify(config_path=args.config, instance_id=args.instance_id, output_dir=args.output_dir)
    print(json.dumps({key: value for key, value in report.items() if key != "results"}, indent=2))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
