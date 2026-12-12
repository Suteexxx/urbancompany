"""Tiny .env reader so no extra dependency is needed."""
import os
from pathlib import Path


def load_env(path=None):
    p = Path(path or os.environ.get("UC_ENV_FILE") or Path(__file__).parent / ".env")
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
