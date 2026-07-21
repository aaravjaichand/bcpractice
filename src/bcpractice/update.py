"""Self-update: check PyPI for a newer release and upgrade in place."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

PYPI_URL = "https://pypi.org/pypi/bcpractice/json"


def fetch_latest_version() -> str:
    """Return the latest released version on PyPI.

    Raises RuntimeError with a user-facing message on failure.
    """
    try:
        with urllib.request.urlopen(PYPI_URL, timeout=10) as response:
            data = json.load(response)
        return data["info"]["version"]
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(
            "Could not reach PyPI to check for updates. Check your connection."
        ) from e
    except (KeyError, ValueError) as e:
        raise RuntimeError("PyPI returned an unexpected response. Try again later.") from e


def parse_version(version: str) -> tuple[int, ...]:
    """Parse a version string into a comparable tuple of integers.

    Non-numeric suffixes are ignored ("0.2.0b1" compares as (0, 2, 0)).
    """
    parts = []
    for piece in version.split("."):
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def detect_install_method() -> str:
    """Detect how bcpractice was installed: 'source', 'pipx', or 'pip'."""
    package_path = Path(__file__).resolve()
    if "site-packages" not in package_path.parts:
        # Editable install or a checkout run directly from the repo
        return "source"

    executable = Path(sys.executable).resolve()
    if "pipx" in executable.parts:
        return "pipx"

    return "pip"


def upgrade_command(method: str) -> list[str]:
    """Return the command that upgrades this installation."""
    if method == "pipx":
        return ["pipx", "upgrade", "bcpractice"]
    return [sys.executable, "-m", "pip", "install", "--upgrade", "bcpractice"]
