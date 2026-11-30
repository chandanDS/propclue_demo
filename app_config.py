"""Application modes are server-controlled and production-safe by default."""
import os


def demo_mode() -> bool:
    return os.environ.get("PROPCLUE_DEMO_MODE") == "1"
