"""Central configuration management using pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_prefix="USB_FW_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environment
    env: Literal["dev", "prod", "test"] = "dev"

    # Paths
    base_dir: Path = Field(default_factory=lambda: Path.home() / ".usb_forensics")
    cases_dir: Path | None = None
    db_path: Path | None = None

    # Logging
    log_level: str = "INFO"

    # Docker / sandbox
    docker_binary: str = "docker"
    docker_sandbox_image: str = "usb-fw-sandbox:latest"

    # LLM
    llm_enabled: bool = False
    llm_provider: Literal["none", "openai", "http"] = "none"
    llm_model: str | None = None
    llm_base_url: str | None = None
    llm_allow_remote_evidence: bool = False

    def resolved_cases_dir(self) -> Path:
        """Resolve cases directory path."""
        if self.cases_dir:
            return self.cases_dir.expanduser()
        return (self.base_dir / "cases").expanduser()

    def resolved_db_path(self) -> Path:
        """Resolve database path."""
        if self.db_path:
            return self.db_path.expanduser()
        return (self.base_dir / "usb_fw.db").expanduser()

    def ensure_dirs(self) -> None:
        """Ensure required directories exist."""
        self.base_dir.expanduser().mkdir(parents=True, exist_ok=True)
        self.resolved_cases_dir().mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> AppSettings:
    """Get cached application settings."""
    settings = AppSettings()
    settings.ensure_dirs()
    return settings


def reset_settings_cache_for_tests() -> None:
    """Reset settings cache for testing."""
    get_settings.cache_clear()

