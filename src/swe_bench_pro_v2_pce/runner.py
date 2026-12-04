"""Only bind the verifier; reuse the proven per-case workdir/history Runner."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from src.swe_rpg_pce.runner import SWERPGPCERunner
from .evaluator import evaluate_pro_v2_apptainer


class SWEProV2PCERunner(SWERPGPCERunner):
    _apptainer_login_shell = False

    def __init__(self, config, capacity_window, **kwargs):
        kwargs.setdefault("evaluator", partial(evaluate_pro_v2_apptainer, snapshot=config.dataset_snapshot))
        super().__init__(config, capacity_window, **kwargs)

    def run(self, case):
        if not self.config.node_local_workspaces:
            return super().run(case)
        with TemporaryDirectory(prefix="vibe-pro-v2-pce-", dir="/tmp", ignore_cleanup_errors=True) as workspace:
            return super().run(case, workspaces_dir=Path(workspace))
