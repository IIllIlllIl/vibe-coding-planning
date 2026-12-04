"""Keep official instructions separate from evaluator-only Harbor assets."""
from dataclasses import dataclass
from src.swe_verified_pce.models import SWEVerifiedPCECase


@dataclass(frozen=True)
class SWEProV2PCECase(SWEVerifiedPCECase):
    working_directory: str
    task_files: dict[str, str]

    @classmethod
    def from_dict(cls, value):
        base = SWEVerifiedPCECase.from_dict(value)
        return cls(**base.__dict__, working_directory=value["working_directory"],
                   task_files=dict(value["task_files"]))

    def agent_projection(self):
        value = super().agent_projection()
        value["repository"].update(dataset_type="pro_v2", working_directory=self.working_directory)
        return value

    def evaluator_input(self):
        return dict(self.source_row)
