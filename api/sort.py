"""Vercel entry point. The work happens in service.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from service import Handler  # noqa: E402


class handler(Handler):
    pass
