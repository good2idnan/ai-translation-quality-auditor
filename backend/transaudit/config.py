from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="TRANSAUDIT_", extra="ignore")
    team_file: Path | None = None
    session_seconds: int = Field(28800, ge=60, le=86400)
    database_url: str = "sqlite:///data/transaudit.db"
    max_bytes: int = Field(10 * 1024**2, gt=0)
    expanded_bytes: int = Field(50 * 1024**2, gt=0)
    max_rows: int = Field(5000, gt=0)
    max_models: int = Field(10, ge=1, le=26)
    max_chars: int = Field(10000, gt=0, le=30000)
    batch: int = Field(50, ge=1, le=500)
    glossary: Path = Path(__file__).with_name("glossary.json")
    critical: int = Field(40, ge=0, le=100)
    major: int = Field(15, ge=0, le=100)
    minor: int = Field(5, ge=0, le=100)
    # Unset permits an explicit GUI selection in single-user mode only.
    # False is an operator lock. True also permits team managers and CLI defaults.
    judge_enabled: bool | None = None
    judge_model: str = ""
    judge_url: str = "http://127.0.0.1:11434"
    judge_timeout: float = Field(45, gt=0, le=600)
