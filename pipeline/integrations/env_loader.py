"""
Lightweight .env file loader.

Loads key=value pairs from .env in the music_pipeline root into os.environ.
Called automatically by registry.py and can be called manually before using
any client.

No external dependencies (no python-dotenv required — pure stdlib).
"""
from __future__ import annotations

import os
from pathlib import Path


def load_env(env_path: Path | None = None) -> dict[str, str]:
    """
    Load a .env file into os.environ.

    Args:
        env_path: Path to the .env file.
                  Defaults to music_pipeline/.env (two levels up from this file).

    Returns:
        Dict of keys that were newly set (already-set vars are NOT overwritten).
    """
    if env_path is None:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"

    if not env_path.exists():
        return {}

    loaded: dict[str, str] = {}

    with env_path.open() as fh:
        for raw_line in fh:
            line = raw_line.strip()
            # Skip comments and blank lines
            if not line or line.startswith("#"):
                continue
            # Skip lines without =
            if "=" not in line:
                continue

            key, _, value = line.partition("=")
            key   = key.strip()
            value = value.strip()

            # Strip surrounding quotes
            if len(value) >= 2 and value[0] in ('"', "'") and value[-1] == value[0]:
                value = value[1:-1]

            # Never overwrite values already in the environment
            if key and key not in os.environ:
                os.environ[key] = value
                loaded[key] = value

    return loaded


# Auto-load on import
_loaded = load_env()
