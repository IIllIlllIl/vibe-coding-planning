"""SWE-bench-Live dataset and evaluator bindings for the shared PCE runner."""
from dataclasses import dataclass, replace
from functools import partial
import json
from pathlib import Path
import re

from src.environment.apptainer_env import ApptainerEnvironment, ApptainerSifCache, _image_to_sif_name
from src.pce_dataset import frozen_source_file
from src.swe_bench_pro_v2_pce.dataset import row_hash
from src.swe_bench_pro_v2_pce.runner import SWEProV2PCERunner
from src.swe_rpg_pce.evaluator import CommandEvaluator, evaluate_swe_rpg_apptainer
from src.swe_verified_pce.config import SWEVerifiedPCEConfig, load_repository_pce_config
from src.swe_verified_pce.dataset import file_sha256
from src.swe_verified_pce.models import FrozenImage, SWEVerifiedPCECase


LIVE_MODE = "swe_live_pce"
LIVE_DATASET = "SWE-bench-Live/MultiLang"
LIVE_EVALUATOR = CommandEvaluator("live", "evaluation/grading.py", "swe_live_official_v1",
    persistent_shell=True, require_observed_targets=False, allow_partial_code_patch=True,
    login_shell=False)
LIVE_CARGO_EVALUATOR = replace(LIVE_EVALUATOR, writable_image_dirs=("/usr/local/rustup", "/usr/local/cargo"))
LIVE_PYTHON_IMAGE_CASE = "jsonata-js__jsonata-809"


@dataclass(frozen=True)
class SWELivePCECase(SWEVerifiedPCECase):
    working_directory = "/testbed"

    def agent_projection(self):
        value = super().agent_projection()
        value["repository"].update(dataset_type="swe_live", working_directory=self.working_directory)
        return value


@dataclass(frozen=True)
class SWELivePCEConfig(SWEVerifiedPCEConfig):
    node_local_workspaces: bool = True

    mode = LIVE_MODE
    dataset = LIVE_DATASET
    dataset_type = "swe_live"


def load_config(path, *, require_api_keys=True):
    config = load_repository_pce_config(path, require_api_keys=require_api_keys,
        expected_mode=LIVE_MODE, config_type=SWELivePCEConfig)
    if (config.docker.workdir != "/testbed" or config.workspace_preparation != "inline"
            or not config.agent_network_disabled
            or config.plan_submission_protocol != "direct_human_markdown_v5"):
        raise ValueError("Live PCE requires the isolated inline Safe PCE workflow at /testbed")
    return config


def load_cases(snapshot, image_manifest_path):
    snapshot = Path(snapshot)
    manifest = json.loads((snapshot / "manifest.json").read_text())
    if (manifest.get("dataset") != LIVE_DATASET or manifest.get("schema_version") != 1
            or not re.fullmatch(r"[a-f0-9]{40}", manifest.get("revision", ""))
            or LIVE_EVALUATOR.source not in manifest["evaluator_files"]):
        raise ValueError("Live requires a complete fixed-revision source snapshot")
    if file_sha256(image_manifest_path) != manifest["image_manifest_sha256"]:
        raise ValueError("Live image manifest differs from frozen source binding")
    images = json.loads(Path(image_manifest_path).read_text())
    if images.get("dataset") != LIVE_DATASET or images.get("revision") != manifest["revision"]:
        raise ValueError("Live image and cohort identities differ")
    for name, digest in manifest["evaluator_files"].items():
        frozen_source_file(snapshot, name, digest)
    source = frozen_source_file(snapshot, manifest["instances_file"], manifest["instances_sha256"])
    with source.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    ids = {row["instance_id"] for row in rows}
    if len(rows) != len(ids) or len(ids) != manifest["instances"] or ids != set(images["records"]):
        raise ValueError("Live source and accepted image coverage differ")
    cases = []
    for row in rows:
        identifier, ref = row["instance_id"], row["docker_image"]
        image = images["records"][identifier]
        digest = image["oci_digest"]
        if (not re.fullmatch(r"[a-zA-Z0-9_.-]+__[a-zA-Z0-9_.-]+", identifier)
                or not re.fullmatch(r"[a-f0-9]{40}", row["base_commit"])
                or image["instance_id"] != identifier or image["requested_ref"] != ref
                or image.get("base_commit_verified") is not True
                or image["base_commit"] != row["base_commit"] or image["repository_path"] != "/testbed"
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
                or image["source_ref"].removeprefix("docker://").removeprefix("docker.io/").removeprefix("index.docker.io/") != f"{ref}@{digest}"
                or not re.fullmatch(r"[a-f0-9]{64}", image["sif_sha256"])
                or image["sif_bytes"] <= 0 or Path(image["sif_path"]).name != _image_to_sif_name(ref)):
            raise ValueError(f"Live image/base receipt mismatch: {identifier}")
        cases.append(SWELivePCECase(instance_id=identifier, repo=row["repo"],
            issue_description=row["problem_statement"], row_sha256=row_hash(row),
            base_commit=row["base_commit"], version=manifest["revision"], difficulty="",
            environment_setup_commit="", source_row=row, test_patch=row["test_patch"], gold_patch=row["patch"],
            fail_to_pass=tuple(row["FAIL_TO_PASS"]), pass_to_pass=tuple(row["PASS_TO_PASS"]),
            image=FrozenImage(requested_ref=ref, sif_path=image["sif_path"], sif_sha256=image["sif_sha256"],
                sif_bytes=image["sif_bytes"], provenance_strength=image["provenance_strength"], oci_digest=digest)))
    return cases, manifest, images


def parse_live_in_frozen_sif(inputs, outputs, *, snapshot, image_manifest, container, capacity_window,
                             timeout):
    """Run the same frozen grader in a known Python SIF if the test SIF lacks Python."""
    manifest = json.loads((Path(snapshot) / "manifest.json").read_text())
    if file_sha256(image_manifest) != manifest["image_manifest_sha256"]:
        raise ValueError("Live parser image manifest differs from frozen source binding")
    image = json.loads(Path(image_manifest).read_text())["records"][LIVE_PYTHON_IMAGE_CASE]
    ref = image["requested_ref"]
    sif = ApptainerSifCache(container.sif_cache_dir, capacity_window).sif_path(ref)
    if (sif != Path(image["sif_path"]) or sif.stat().st_size != image["sif_bytes"]
            or file_sha256(sif) != image["sif_sha256"]):
        raise ValueError("Live parser SIF differs from frozen image receipt")
    env = ApptainerEnvironment(image=ref, cwd="/tmp", sif_cache_dir=container.sif_cache_dir,
        capacity_window=capacity_window, timeout=timeout, writable_tmpfs=False,
        login_shell=False, isolate_tmp=True, network_disabled=True,
        run_args=["--containall", "--no-mount", "cwd", "--bind", f"{inputs}:/rpg-eval-input:ro",
                  "--bind", f"{outputs}:/rpg-eval-output"])
    try:
        result = env.execute("python3 /rpg-eval-input/eval_driver.py")
        return {**result, "parser_sif_sha256": image["sif_sha256"]}
    finally:
        env.cleanup()


def evaluate_live_apptainer(patch, case, *, snapshot, image_manifest, **kwargs):
    commands = (*case.source_row["rebuild_cmds"], *case.source_row["test_cmds"])
    uses_cargo = any(re.search(r"(?<![\w.-])cargo\s", command) for command in commands)
    profile = LIVE_CARGO_EVALUATOR if uses_cargo else LIVE_EVALUATOR
    fallback = partial(parse_live_in_frozen_sif, snapshot=snapshot, image_manifest=image_manifest)
    return evaluate_swe_rpg_apptainer(patch, case, snapshot=snapshot, profile=profile, parser_fallback=fallback,
        **kwargs)


class SWELivePCERunner(SWEProV2PCERunner):
    def __init__(self, config, capacity_window, **kwargs):
        kwargs.setdefault("evaluator", partial(evaluate_live_apptainer, snapshot=config.dataset_snapshot,
                                                image_manifest=config.image_manifest))
        super().__init__(config, capacity_window, **kwargs)
