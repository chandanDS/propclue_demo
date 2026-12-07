"""Application modes are server-controlled and production-safe by default."""
import os
from pathlib import Path
from dotenv import dotenv_values


def local_setting(name: str, default: str = "") -> str:
    """Explicit process settings take priority over the ignored local development file."""
    if name in os.environ:
        return os.environ[name]
    return str(dotenv_values(Path(__file__).resolve().parent / ".env.local").get(name) or default)


def demo_mode() -> bool:
    return local_setting("PROPCLUE_DEMO_MODE") == "1"
