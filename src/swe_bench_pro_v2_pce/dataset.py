"""Freeze original Pro v2 rows/task bundles and bind already audited SIFs."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tomllib

from src.pce_dataset import frozen_source_file
from src.swe_bench_pro_pce.dataset import _list
from src.swe_verified_pce.dataset import file_sha256
from src.swe_verified_pce.models import FrozenImage
from .models import SWEProV2PCECase

DATASET = "ScaleAI/SWE-bench_Pro"
TASK_FILES = ("instruction.md", "task.toml", "environment/Dockerfile",
              "tests/test.sh", "tests/run_script.sh", "tests/parser.py", "tests/config.json",
              "tests/test_patch.patch", "solution/gold_patch.diff", "solution/solve.sh")


def image_ref(identifier):
    return "ghcr.io/scaleapi/swe-bench_pro-v2:" + identifier


def row_hash(row):
    return hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":")).encode()).hexdigest()


def task_file(snapshot, case, name):
    if name not in TASK_FILES:
        raise ValueError("Unknown Pro v2 task asset")
    relative = f"tasks/{case.instance_id}/{name}"
    return frozen_source_file(snapshot, relative, case.task_files[name])


def _cases(snapshot, wrappers, images):
    cases = []
    for wrapper in wrappers:
        row = wrapper["source_row"]
        identifier = row["instance_id"]
        if (not re.fullmatch(r"instance_[a-zA-Z0-9_.-]+", identifier)
                or not isinstance(row.get("repo_language"), str) or not row["repo_language"].strip()
                or wrapper["row_sha256"] != row_hash(row)
                or not re.fullmatch(r"[0-9a-f]{40}", row["base_commit"])):
            raise ValueError("Invalid Pro v2 frozen row identity")
        assets = wrapper["task_files"]
        if set(assets) != set(TASK_FILES):
            raise ValueError(f"Incomplete Pro v2 task bundle: {identifier}")
        paths = {name: frozen_source_file(snapshot, f"tasks/{identifier}/{name}", digest)
                 for name, digest in assets.items()}
        meta = tomllib.loads(paths["task.toml"].read_text())
        config = json.loads(paths["tests/config.json"].read_text())
        ref = image_ref(identifier)
        image = images["records"].get(ref, {})
        if (image.get("instance_id") != identifier or image.get("status") != "audited"
                or image.get("base_commit_verified") is not True
                or image.get("expected_base_commit") != row["base_commit"]
                or image.get("repository_path") != wrapper["working_directory"]
                or wrapper["working_directory"] not in {"/app", "/testbed"}
                or not re.fullmatch(r"[0-9a-f]{64}", image.get("sif_sha256", ""))
                or int(image.get("sif_bytes", 0)) < 1):
            raise ValueError(f"Pro v2 image/base/workdir was not accepted: {identifier}")
        if (meta["environment"]["docker_image"] != ref
                or meta["agent"].get("network_mode") != "no-network"):
            raise ValueError(f"Pro v2 Harbor identity/policy differs: {identifier}")
        for field in ("fail_to_pass", "pass_to_pass", "selected_test_files_to_run"):
            if set(_list(row[field], field=field, instance_id=identifier)) != set(
                    _list(config[field], field=field, instance_id=identifier)):
                raise ValueError(f"Pro v2 task/HF versions disagree: {identifier}/{field}")
        for field, name in (("patch", "solution/gold_patch.diff"), ("test_patch", "tests/test_patch.patch")):
            if row[field].rstrip("\n") != paths[name].read_text().rstrip("\n"):
                raise ValueError(f"Pro v2 task/HF versions disagree: {identifier}/{field}")
        cases.append(SWEProV2PCECase(instance_id=identifier, row_sha256=wrapper["row_sha256"],
            issue_description=paths["instruction.md"].read_text(), repo=row["repo"],
            base_commit=row["base_commit"], version="v2", difficulty="", environment_setup_commit="",
            test_patch=row["test_patch"], gold_patch=row["patch"], source_row=row,
            fail_to_pass=_list(config["fail_to_pass"], field="fail_to_pass", instance_id=identifier),
            pass_to_pass=_list(config["pass_to_pass"], field="pass_to_pass", instance_id=identifier),
            image=FrozenImage(requested_ref=ref, sif_path=image["sif_path"],
                sif_sha256=image["sif_sha256"], sif_bytes=int(image["sif_bytes"]),
                provenance_strength=image["provenance_strength"], oci_digest=image.get("oci_digest")),
            working_directory=wrapper["working_directory"], task_files=dict(assets)))
    if len({case.instance_id for case in cases}) != len(cases):
        raise ValueError("Duplicate Pro v2 task IDs")
    return cases


def load_pro_v2_pce_cases(snapshot, image_manifest_path):
    snapshot = Path(snapshot)
    manifest = json.loads((snapshot / "manifest.json").read_text())
    if (manifest.get("schema_version") != 1 or manifest.get("dataset") != DATASET
            or manifest.get("dataset_version") != "v2" or manifest.get("complete") is not True
            or manifest.get("provisional") or not re.fullmatch(r"[0-9a-f]{40}", manifest.get("revision", ""))
            or not re.fullmatch(r"[0-9a-f]{40}", manifest.get("task_bundle_revision", ""))):
        raise ValueError("Pro v2 requires a complete version-pinned task snapshot")
    if file_sha256(Path(image_manifest_path)) != manifest["image_manifest_sha256"]:
        raise ValueError("Pro v2 image manifest differs from the frozen task source")
    path = frozen_source_file(snapshot, manifest["instances_file"], manifest["instances_sha256"])
    wrappers = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if len(wrappers) != manifest["instances"]:
        raise ValueError("Pro v2 task count mismatch")
    images = json.loads(Path(image_manifest_path).read_text())
    return _cases(snapshot, wrappers, images), manifest, images


def prepare_snapshot(*, parquet, source_manifest, official_checkout, official_revision,
                     image_manifest, destination, instance_ids=None):
    """Mechanical packaging only; never execute dataset scripts on the Host."""
    import pyarrow.parquet as pq
    from src.optimization.safe_pce_preparation import _write_once
    source = json.loads(Path(source_manifest).read_text())
    checkout, destination = Path(official_checkout), Path(destination)
    if (source.get("dataset") != DATASET or source.get("dataset_version") != "v2"
            or file_sha256(Path(parquet)) != source["source_parquet_sha256"]):
        raise ValueError("Pro v2 parquet/source authority differs")
    head = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output(["git", "-C", str(checkout), "status", "--porcelain",
                                     "--untracked-files=no", "--", "v2"], text=True).strip()
    if head != official_revision or dirty:
        raise ValueError("Pro v2 official task checkout is not the frozen clean revision")
    rows = {row["instance_id"]: row for row in pq.read_table(parquet).to_pylist()}
    selected = (sorted(identifier for identifier, row in rows.items()
                       if row["repo_language"].strip().casefold() == "python")
                if instance_ids is None else list(instance_ids))
    if not selected or len(set(selected)) != len(selected) or set(selected) - rows.keys():
        raise ValueError("Pro v2 selection must contain distinct available tasks")
    images = json.loads(Path(image_manifest).read_text())
    wrappers = []
    for identifier in selected:
        if not re.fullmatch(r"instance_[a-zA-Z0-9_.-]+", identifier):
            raise ValueError("Unsafe Pro v2 task ID")
        assets = {}
        for name in TASK_FILES:
            original = checkout / "v2/tasks" / identifier / name
            content = original.read_bytes()
            assets[name] = hashlib.sha256(content).hexdigest()
            _write_once(destination / "tasks" / identifier / name, content)
        row = rows[identifier]
        wrappers.append({"source_row": row, "row_sha256": row_hash(row), "task_files": assets,
                         "working_directory": images["records"][image_ref(identifier)]["repository_path"]})
    _cases(destination, wrappers, images)
    content = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in wrappers).encode()
    manifest = {"schema_version": 1, "dataset": DATASET, "dataset_version": "v2",
        "revision": source["revision"], "task_bundle_revision": official_revision,
        "complete": True, "provisional": False, "instances": len(wrappers),
        "instances_file": "instances.jsonl", "instances_sha256": hashlib.sha256(content).hexdigest(),
        "source_manifest_sha256": file_sha256(Path(source_manifest)),
        "source_parquet_sha256": source["source_parquet_sha256"],
        "image_manifest_sha256": file_sha256(Path(image_manifest)),
        "agent_task_projection": "unchanged_official_instruction_md_only_v1"}
    _write_once(destination / "instances.jsonl", content)
    _write_once(destination / "images.json", Path(image_manifest).read_bytes())
    manifest_content = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    _write_once(destination / "manifest.json", manifest_content)
    _write_once(destination / "selection.json", (json.dumps({"schema_version": 1,
        "selected_instance_ids": selected, "source_manifest_sha256": hashlib.sha256(manifest_content).hexdigest(),
        "image_manifest_sha256": manifest["image_manifest_sha256"]}, indent=2, sort_keys=True) + "\n").encode())
    return manifest
