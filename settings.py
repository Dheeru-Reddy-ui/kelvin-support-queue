"""Load MODEL_* settings from .env.local for local runs. That file is git-ignored; see .env.example."""
import os
from pathlib import Path


def load_local_settings():
    path = Path(__file__).with_name(".env.local")
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, found, value = line.partition("=")
            if found and name.startswith("MODEL_"):
                os.environ.setdefault(name, value.strip().strip('"'))
