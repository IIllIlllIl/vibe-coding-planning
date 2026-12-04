"""Compute diagnostics reuse transport and retain failed checks without labels."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts.tools import prepare_swe_rpg_runtime as prep
from src.exceptions import ControllerYield
from src.swe_rpg_pce.config import load_swe_rpg_pce_config


@pytest.fixture
def preparation_config(tmp_path, monkeypatch):
    def create(task_count=2):
        path = tmp_path / "preparation.yaml"
        ids = [f"owner__repo-{index}" for index in range(task_count)]
        selection = tmp_path / "selection.json"
        selection.write_text(json.dumps({"schema_version": 1, "selected_instance_ids": ids}))
        manifest = tmp_path / "manifest.json"
        manifest.write_text(json.dumps({"schema_version": 1}))
        images = tmp_path / "images.json"
        images.write_text(json.dumps({"records": {}}))
        model = {"model": "fixture", "api_base": "https://example.invalid"}
        path.write_text(yaml.safe_dump({
            "mode": "swe_rpg_pce",
            "paths": {"dataset_snapshot": str(tmp_path), "selection_manifest": str(selection),
                      "image_manifest": str(images), "run_dir": str(tmp_path / "run")},
            "prompts": {"plan_system": "Plan", "plan_instance": "{{ task }}",
                        "code_system": "Implement", "code_instance": "{{ plan }}"},
            "plan": {**model, "submission_protocol": "direct_human_markdown_v5"},
            "code": model,
            "container": {"sif_cache_dir": str(tmp_path / "sifs")},
            "hpc": {"max_running_array_tasks": 3},
            "evaluator": {"slurm_timeout_outcome": "unknown"},
        }))
        cases = [SimpleNamespace(instance_id=identifier) for identifier in ids]
        monkeypatch.setattr(prep, "load_swe_rpg_pce_cases", lambda *a: (cases, {}, {}))
        return path
    return create


@pytest.mark.parametrize("task_count", [1, 3, 8])
def test_no_model_config_and_whole_wave_use_existing_transport(tmp_path, monkeypatch, preparation_config, task_count):
    path = preparation_config(task_count)
    config = load_swe_rpg_pce_config(path, require_api_keys=False)
    result = prep.coordinate(path)
    script = Path(result["script"]).read_text()
    assert script.startswith("#!/bin/bash -l\n")
    assert result["tasks"] == task_count and result["model_calls"] == 0
    indices = ",".join(map(str, range(task_count)))
    throttle = "%3" if task_count > 3 else ""
    assert f"#SBATCH --array={indices}{throttle}\n" in script
    assert "#SBATCH --mem=4G" in script and "#SBATCH --cpus-per-task=1" in script
    assert f"#SBATCH --time={config.hpc.time}" in script
    assert "source \"${ENV_FILE}\"" not in script
    assert "scripts.tools.prepare_swe_rpg_runtime" in script
    def run(self, **kwargs):
        assert len(kwargs["tasks"]) == task_count
        raise ControllerYield(batch_dir=str(tmp_path), job_id="123", reason="waiting")
    monkeypatch.setattr(prep.SlurmTaskBatch, "run", run)
    assert prep.coordinate(path, submit=True)["job_id"] == "123"


@pytest.mark.parametrize("failed", [None, "history", "calibration"])
def test_worker_uses_existing_entries_and_keeps_independent_checks(tmp_path, monkeypatch, preparation_config, failed):
    path = preparation_config(1)
    config, _ = prep.binding(path)
    task = tmp_path / "task.json"
    task.write_text(json.dumps(dict(fingerprint=prep.identity(config), instance_id=config.instance_ids[0],
                                    role="rpg_runtime_preparation")))
    seen = []
    def run(command, **kwargs):
        module = command[2]
        kind = "history" if "preheat" in module else "calibration"
        seen.append(kind)
        output = Path(command[command.index("--output-dir") + 1])
        output.mkdir(parents=True)
        name = "history_preheat_summary.json" if kind == "history" else "report.json"
        payload = {"records": [{"instance_id": "one", "status": "cached"}]} if kind == "history" else {"passed": kind != failed}
        (output / name).write_text(json.dumps(payload))
        return SimpleNamespace(returncode=2 if kind == failed else 0)
    monkeypatch.setattr(prep.subprocess, "run", run)
    result = prep.worker(path, task, tmp_path / "output.json", tmp_path / "attempt")
    assert seen == ["history", "calibration"]
    assert result["status"] == "completed" and result["model_calls"] == 0
    for kind, check in result["checks"].items():
        assert check["passed"] == (kind != failed)
        assert len(check["report_sha256"]) == 64
    assert "score" not in result


def test_fingerprint_binds_inputs_and_diagnostic_sources(preparation_config):
    config, _ = prep.binding(preparation_config())
    original = prep.identity(config)
    config.selection_manifest.write_text(config.selection_manifest.read_text() + "\n")
    assert len(original) == 64 and prep.identity(config) != original


def test_history_only_is_fingerprinted_and_never_runs_calibration(tmp_path, monkeypatch, preparation_config):
    path = preparation_config(1)
    config, _ = prep.binding(path)
    fingerprint = prep.identity(config, ("history",))
    assert prep.identity(config) != fingerprint
    manifest = tmp_path / "task.json"
    instance_id = config.instance_ids[0]
    manifest.write_text(json.dumps(dict(fingerprint=fingerprint, instance_id=instance_id, checks=["history"])))
    seen = []
    def run(command, **kwargs):
        seen.append(command[2])
        output = Path(command[command.index("--output-dir")+1]);output.mkdir(parents=True)
        (output / "history_preheat_summary.json").write_text(json.dumps({"records":[{"status":"prepared"}]}))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(prep.subprocess, "run", run)
    result = prep.worker(path, manifest, tmp_path / "output.json", tmp_path / "attempt")
    assert seen == ["scripts.tools.preheat_polybench_repository_history"]
    assert set(result["checks"]) == {"history"} and result["checks"]["history"]["passed"]
    task = SimpleNamespace(instance_id=instance_id)
    prep.validate(task, result, fingerprint, ("history",))
    result["checks"]["history"]["passed"] = False
    with pytest.raises(ValueError, match="retry"):
        prep.validate(task, result, fingerprint, ("history",))


def test_history_only_reuses_shared_array_with_one_task_per_case(preparation_config):
    path = preparation_config()
    config, _ = prep.binding(path)
    result = prep.coordinate(path, checks=["history"])
    manifests = list(Path(result["batch_dir"]).glob("tasks/*.json"))
    assert len(manifests) == len(config.instance_ids)
    assert all(json.loads(p.read_text())["checks"] == ["history"] for p in manifests)
