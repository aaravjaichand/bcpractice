"""Configuration management for providers, models, and API keys."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Literal

CONFIG_DIR = Path.home() / ".bcpractice"
CONFIG_FILE = CONFIG_DIR / "config.json"

Provider = Literal["claude-code", "openai", "anthropic"]

# Default model per provider. The claude-code provider accepts Claude Code's
# model aliases; the API providers take full model IDs.
DEFAULT_MODELS: dict[str, str] = {
    "claude-code": "sonnet",
    "anthropic": "claude-sonnet-5",
    "openai": "gpt-4o",
}


def infer_env_provider() -> Provider | None:
    """Infer a provider from environment variables when no config exists."""
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


@dataclass
class Config:
    provider: Provider | None = None
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    model: str | None = None  # None means the provider default
    default_length: str = "medium"  # quick, medium, full

    def effective_provider(self) -> Provider | None:
        """The configured provider, falling back to environment variables."""
        return self.provider or infer_env_provider()

    def effective_model(self) -> str | None:
        """The configured model, falling back to the provider default."""
        provider = self.effective_provider()
        if provider is None:
            return None
        return self.model or DEFAULT_MODELS[provider]

    def get_api_key(self) -> str | None:
        """Get the API key for the effective provider."""
        provider = self.effective_provider()
        if provider == "openai":
            return self.openai_api_key or os.environ.get("OPENAI_API_KEY")
        elif provider == "anthropic":
            return self.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY")
        return None

    def is_configured(self) -> bool:
        """Check whether generation can run with the current configuration."""
        provider = self.effective_provider()
        if provider is None:
            return False
        if provider == "claude-code":
            # Credentials are resolved by the Claude Code runtime at call time.
            return True
        return self.get_api_key() is not None

    def auth_source(self) -> str:
        """Human-readable description of where credentials come from."""
        provider = self.effective_provider()
        if provider == "claude-code":
            return "Claude Code login (resolved at run time)"
        if provider == "openai":
            if self.openai_api_key:
                return f"stored key ({CONFIG_FILE})"
            if os.environ.get("OPENAI_API_KEY"):
                return "OPENAI_API_KEY environment variable"
        if provider == "anthropic":
            if self.anthropic_api_key:
                return f"stored key ({CONFIG_FILE})"
            if os.environ.get("ANTHROPIC_API_KEY"):
                return "ANTHROPIC_API_KEY environment variable"
        return "not configured"


def load_config() -> Config:
    """Load configuration from file or return defaults."""
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE) as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            return Config()
        if not isinstance(data, dict):
            return Config()
        # Ignore unknown keys so configs written by other versions still load.
        known = {f.name for f in fields(Config)}
        return Config(**{k: v for k, v in data.items() if k in known})
    return Config()


def save_config(config: Config) -> None:
    """Save configuration to file."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w") as f:
        json.dump(asdict(config), f, indent=2)
    # Secure the config file (owner read/write only)
    os.chmod(CONFIG_FILE, 0o600)


def clear_config() -> None:
    """Remove the configuration file."""
    if CONFIG_FILE.exists():
        CONFIG_FILE.unlink()


# Length presets: (min_problems, max_problems)
LENGTH_PRESETS = {
    "quick": (5, 8),
    "medium": (12, 15),
    "full": (20, 25),
}


def get_problem_count(length: str) -> int:
    """Get the target problem count for a length preset."""
    min_count, max_count = LENGTH_PRESETS.get(length, LENGTH_PRESETS["medium"])
    # Return the midpoint
    return (min_count + max_count) // 2
