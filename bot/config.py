"""Runtime configuration loaded from environment variables / .env."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from bot.constants import TELEGRAM_DOWNLOAD_LIMIT, VERSION

_TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
        case_sensitive=False,
    )

    bot_token: str = Field(default="", alias="BOT_TOKEN")
    admin_ids: str = Field(default="", alias="ADMIN_IDS")
    database_path: Path = Field(default=Path("data/cleanroom.sqlite3"), alias="DATABASE_PATH")
    default_language: Literal["en", "hi"] = Field(default="en", alias="DEFAULT_LANGUAGE")

    free_daily_limit: int = Field(default=25, ge=0, le=10_000, alias="FREE_DAILY_LIMIT")
    cooldown_seconds: float = Field(default=1.5, ge=0.0, le=120.0, alias="COOLDOWN_SECONDS")
    max_file_bytes: int = Field(
        default=TELEGRAM_DOWNLOAD_LIMIT, ge=1024, le=TELEGRAM_DOWNLOAD_LIMIT, alias="MAX_FILE_BYTES"
    )
    max_image_pixels: int = Field(default=50_000_000, ge=100_000, le=200_000_000, alias="MAX_IMAGE_PIXELS")
    max_output_bytes: int = Field(default=45 * 1024 * 1024, ge=1024 * 1024, le=50 * 1024 * 1024, alias="MAX_OUTPUT_BYTES")
    album_debounce_seconds: float = Field(default=1.4, ge=0.05, le=10.0, alias="ALBUM_DEBOUNCE_SECONDS")
    max_batch_files: int = Field(default=30, ge=1, le=100, alias="MAX_BATCH_FILES")
    max_zip_total_bytes: int = Field(default=80 * 1024 * 1024, ge=1024 * 1024, le=500 * 1024 * 1024, alias="MAX_ZIP_TOTAL_BYTES")
    max_concurrent_jobs: int = Field(default=4, ge=1, le=32, alias="MAX_CONCURRENT_JOBS")

    report_card_enabled: bool = Field(default=True, alias="REPORT_CARD_ENABLED")
    maintenance_mode: bool = Field(default=False, alias="MAINTENANCE_MODE")
    drop_pending_updates: bool = Field(default=False, alias="DROP_PENDING_UPDATES")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    support_contact: str = Field(default="", alias="SUPPORT_CONTACT")
    environment: Literal["dev", "test", "prod"] = Field(default="prod", alias="ENVIRONMENT")

    # Optional webhook transport. When WEBHOOK_URL is empty the bot uses polling.
    webhook_url: str = Field(default="", alias="WEBHOOK_URL")
    webhook_listen: str = Field(default="0.0.0.0", alias="WEBHOOK_LISTEN")
    webhook_port: int = Field(default=8443, ge=1, le=65535, alias="WEBHOOK_PORT")
    webhook_path: str = Field(default="cleanroom", alias="WEBHOOK_PATH")
    webhook_secret: str = Field(default="", alias="WEBHOOK_SECRET")

    font_regular: str = Field(default="", alias="CLEANROOM_FONT_REGULAR")
    font_bold: str = Field(default="", alias="CLEANROOM_FONT_BOLD")
    font_mono: str = Field(default="", alias="CLEANROOM_FONT_MONO")
    version: str = Field(default=VERSION, alias="APP_VERSION")

    # -- validators ---------------------------------------------------------
    @field_validator("bot_token")
    @classmethod
    def _validate_token(cls, value: str) -> str:
        token = (value or "").strip()
        if token and not _TOKEN_RE.match(token):
            raise ValueError("BOT_TOKEN must look like 123456789:AA... (digits:colon:token)")
        return token

    @field_validator("admin_ids")
    @classmethod
    def _validate_admins(cls, value: str) -> str:
        raw = re.split(r"[\s,;]+", (value or "").strip())
        ids: list[str] = []
        seen: set[int] = set()
        for item in raw:
            if not item:
                continue
            if not item.lstrip("-").isdigit():
                raise ValueError(f"ADMIN_IDS contains a non-numeric id: {item!r}")
            number = int(item)
            if number in seen:
                continue
            seen.add(number)
            ids.append(str(number))
        return ",".join(ids)

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = (value or "INFO").upper()
        if level not in _LOG_LEVELS:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(_LOG_LEVELS)}")
        return level

    @field_validator("support_contact")
    @classmethod
    def _validate_support_contact(cls, value: str) -> str:
        contact = (value or "").strip()
        if len(contact) > 120:
            raise ValueError("SUPPORT_CONTACT must be 120 characters or fewer")
        if any(ch in contact for ch in "<>&"):
            raise ValueError("SUPPORT_CONTACT must not contain HTML characters (<, >, &)")
        if any(ord(ch) < 32 for ch in contact):
            raise ValueError("SUPPORT_CONTACT must not contain control characters")
        return contact

    @field_validator("database_path")
    @classmethod
    def _expand_db_path(cls, value: Path) -> Path:
        return value.expanduser()

    @field_validator("webhook_url")
    @classmethod
    def _validate_webhook_url(cls, value: str) -> str:
        url = (value or "").strip().rstrip("/")
        if not url:
            return ""
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("WEBHOOK_URL must be a full https:// URL, e.g. https://bot.example.com")
        if parsed.query or parsed.fragment:
            raise ValueError("WEBHOOK_URL must not contain a query string or fragment")
        return url

    @field_validator("webhook_path")
    @classmethod
    def _validate_webhook_path(cls, value: str) -> str:
        path = (value or "").strip().strip("/")
        if not path:
            path = "cleanroom"
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", path):
            raise ValueError("WEBHOOK_PATH must be a single URL segment using letters, digits, '-' or '_'")
        return path

    @field_validator("webhook_secret")
    @classmethod
    def _validate_webhook_secret(cls, value: str) -> str:
        secret = (value or "").strip()
        if secret and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
            raise ValueError("WEBHOOK_SECRET may only use letters, digits, '-' and '_' (max 256)")
        return secret

    # -- derived values -----------------------------------------------------
    @property
    def use_webhook(self) -> bool:
        return bool(self.webhook_url)

    @property
    def webhook_endpoint(self) -> str:
        return f"{self.webhook_url}/{self.webhook_path}" if self.webhook_url else ""

    @property
    def admins(self) -> frozenset[int]:
        return frozenset(int(part) for part in self.admin_ids.split(",") if part)

    @property
    def is_production(self) -> bool:
        return self.environment == "prod"

    def is_admin(self, user_id: int | None) -> bool:
        return user_id is not None and int(user_id) in self.admins

    def validate_runtime(self) -> None:
        """Raise a clear error when required runtime values are missing."""
        if not self.bot_token:
            raise ValueError("BOT_TOKEN is not set. Copy .env.example to .env and add your token.")
        if not _TOKEN_RE.match(self.bot_token):
            raise ValueError("BOT_TOKEN has an invalid format.")

    def apply_font_env(self) -> None:
        """Expose font overrides to the report renderer via environment variables."""
        import os

        for style, value in (
            ("REGULAR", self.font_regular),
            ("BOLD", self.font_bold),
            ("MONO", self.font_mono),
        ):
            if value:
                os.environ[f"CLEANROOM_FONT_{style}"] = value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
