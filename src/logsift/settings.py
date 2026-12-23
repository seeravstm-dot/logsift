"""Settings from the environment or a .env file; command-line options win."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from logsift.logs import LogLevel


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOGSIFT_", env_file=".env", extra="ignore")

    similarity: float = Field(default=0.5, gt=0, le=1)
    depth: int = Field(default=2, ge=1, le=8)
    max_children: int = Field(default=100, ge=2)
    poll_interval: float = Field(default=0.25, gt=0)
    log_level: LogLevel = "warning"
    json_logs: bool = False
