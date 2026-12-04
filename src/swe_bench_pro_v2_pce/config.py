"""Versioned identity; retain the established Safe PCE configuration parser."""
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from src.swe_verified_pce.config import SWEVerifiedPCEConfig, load_repository_pce_config


@dataclass(frozen=True)
class SWEProV2PCEConfig(SWEVerifiedPCEConfig):
    node_local_workspaces: bool = False

    mode = "swe_bench_pro_v2_pce"
    dataset = "ScaleAI/SWE-bench_Pro"
    dataset_type = "pro_v2"


def load_pro_v2_pce_config(path, *, require_api_keys=True):
    config = load_repository_pce_config(path, require_api_keys=require_api_keys,
        expected_mode=SWEProV2PCEConfig.mode, config_type=SWEProV2PCEConfig)
    if config.plan_submission_protocol != "direct_human_markdown_v5":
        raise ValueError("Pro v2 requires the current Safe PCE Plan protocol")
    if not config.agent_network_disabled:
        raise ValueError("Pro v2 Agent phases must use the shared offline policy")
    execution = yaml.safe_load(Path(path).read_text()).get("execution", {})
    node_local = execution.get("node_local_workspaces", False)
    if type(node_local) is not bool:
        raise ValueError("execution.node_local_workspaces must be a boolean")
    if node_local and config.workspace_preparation != "inline":
        raise ValueError("node-local workspaces require inline preparation on the same node")
    return replace(config, node_local_workspaces=node_local) if node_local else config
