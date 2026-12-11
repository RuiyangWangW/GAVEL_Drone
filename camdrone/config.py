"""configs/default.yaml: every number the pipeline uses."""
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
DEFAULT = REPO / "configs" / "default.yaml"


def load_config(path=DEFAULT) -> dict:
    return yaml.safe_load(Path(path).read_text())
