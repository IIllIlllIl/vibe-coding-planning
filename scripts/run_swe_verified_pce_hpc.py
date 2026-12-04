#!/usr/bin/env python3
"""Advance the resume-safe SWE-Verified PCE controller by one invocation."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.swe_verified_pce.controller import run_swe_verified_pce  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    from src.optimization.safe_pce_execution import load_pce_config
    from src.pce_dataset import repository_pce_dataset
    mode, config = load_pce_config(args.config, require_api_keys=True)
    dataset = repository_pce_dataset(mode) if mode != "swe_verified_pce" else None
    result = run_swe_verified_pce(config, dataset=dataset)
    if result is None:
        print(f"{mode} controller yielded after durable asynchronous work.")
    else:
        print(
            f"{mode} finished: "
            f"status={result['status']} completed={result['completed_instances']} "
            f"incomplete={result['incomplete_instances']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
