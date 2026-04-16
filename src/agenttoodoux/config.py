"""Configuration for AgentTooDoux.

Loads settings from environment variables with sensible defaults
for local development.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_prefix="ATD_")

    database_url: str = "sqlite:///atd_dev.db"
    storage_type: str = "local"
    storage_root: str = "./storage/"
    heartbeat_ttl_seconds: int = Field(default=300, ge=1)
