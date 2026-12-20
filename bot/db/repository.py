"""Async SQLite repository built on aiosqlite."""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, replace
from pathlib import Path

import aiosqlite

from bot.utils.formatting import iso_now, today_utc

SCHEMA_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY,
    username      TEXT,
    first_name    TEXT NOT NULL DEFAULT '',
    language      TEXT NOT NULL DEFAULT 'en',
    is_blocked    INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    user_id        INTEGER PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    mode           TEXT NOT NULL DEFAULT 'standard',
    output_format  TEXT NOT NULL DEFAULT 'original',
    quality        INTEGER NOT NULL DEFAULT 92,
    report_card    INTEGER NOT NULL DEFAULT 1,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    action      TEXT NOT NULL,
    files       INTEGER NOT NULL DEFAULT 0,
    bytes_in    INTEGER NOT NULL DEFAULT 0,
    bytes_out   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_usage_user_time ON usage_events(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_usage_time ON usage_events(created_at);

CREATE TABLE IF NOT EXISTS runtime_flags (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class UserRecord:
    user_id: int
    username: str | None
    first_name: str
    language: str
    is_blocked: bool
    created_at: str
    last_seen_at: str


@dataclass(frozen=True)
class UserSettings:
    mode: str = "standard"
    output_format: str = "original"
    quality: int = 92
    report_card: bool = True
    language: str = "en"

    def with_changes(self, **changes) -> "UserSettings":
        return replace(self, **changes)


@dataclass(frozen=True)
class Stats:
    total_users: int = 0
    active_today: int = 0
    blocked_users: int = 0
    total_files: int = 0
    total_bytes_in: int = 0
    total_bytes_out: int = 0
    cleans: int = 0
    inspections: int = 0
    batches: int = 0


class Database:
    """Single-connection async repository. Call ``connect`` before use."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    # -- lifecycle ----------------------------------------------------------
    async def connect(self) -> None:
        if self._conn is not None:
            return
        if self.path != ":memory:":
            Path(self.path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self.path)
        if self.path != ":memory:":
            try:
                os.chmod(self.path, 0o600)
            except OSError:  # pragma: no cover - platform without POSIX permissions
                pass
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys = ON")
        await conn.execute("PRAGMA busy_timeout = 5000")
        if self.path != ":memory:":
            await conn.execute("PRAGMA journal_mode = WAL")
        self._conn = conn
        await self._migrate()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def __aenter__(self) -> "Database":
        await self.connect()
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.close()

    def _require(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database.connect() must be awaited first")
        return self._conn

    async def _migrate(self) -> None:
        conn = self._require()
        cursor = await conn.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        version = int(row[0]) if row else 0
        if version < SCHEMA_VERSION:
            await conn.executescript(SCHEMA_SQL)
            await conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            await conn.commit()

    async def ping(self) -> bool:
        conn = self._require()
        cursor = await conn.execute("SELECT 1")
        row = await cursor.fetchone()
        return bool(row and row[0] == 1)

    # -- users & settings ---------------------------------------------------
    async def upsert_user(
        self,
        user_id: int,
        username: str | None = None,
        first_name: str = "",
        language_hint: str = "en",
    ) -> UserRecord:
        conn = self._require()
        now = iso_now()
        language = "hi" if (language_hint or "").lower().startswith("hi") else "en"
        async with self._write_lock:
            await conn.execute(
                """
                INSERT INTO users (user_id, username, first_name, language, is_blocked, created_at, last_seen_at)
                VALUES (?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    first_name = excluded.first_name,
                    last_seen_at = excluded.last_seen_at
                """,
                (int(user_id), username, first_name or "", language, now, now),
            )
            await conn.execute(
                "INSERT OR IGNORE INTO settings (user_id, updated_at) VALUES (?, ?)",
                (int(user_id), now),
            )
            await conn.commit()
        record = await self.get_user(user_id)
        assert record is not None
        return record

    async def get_user(self, user_id: int) -> UserRecord | None:
        conn = self._require()
        cursor = await conn.execute("SELECT * FROM users WHERE user_id = ?", (int(user_id),))
        row = await cursor.fetchone()
        if row is None:
            return None
        return UserRecord(
            user_id=int(row["user_id"]),
            username=row["username"],
            first_name=row["first_name"] or "",
            language=row["language"] or "en",
            is_blocked=bool(row["is_blocked"]),
            created_at=row["created_at"],
            last_seen_at=row["last_seen_at"],
        )

    async def get_settings(self, user_id: int) -> UserSettings:
        conn = self._require()
        cursor = await conn.execute(
            """
            SELECT s.mode, s.output_format, s.quality, s.report_card, u.language
            FROM settings s JOIN users u ON u.user_id = s.user_id
            WHERE s.user_id = ?
            """,
            (int(user_id),),
        )
        row = await cursor.fetchone()
        if row is None:
            return UserSettings()
        return UserSettings(
            mode=row["mode"],
            output_format=row["output_format"],
            quality=int(row["quality"]),
            report_card=bool(row["report_card"]),
            language=row["language"] or "en",
        )

    async def update_settings(self, user_id: int, settings: UserSettings) -> UserSettings:
        conn = self._require()
        now = iso_now()
        async with self._write_lock:
            await conn.execute(
                """
                UPDATE settings
                SET mode = ?, output_format = ?, quality = ?, report_card = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (
                    settings.mode,
                    settings.output_format,
                    int(settings.quality),
                    1 if settings.report_card else 0,
                    now,
                    int(user_id),
                ),
            )
            await conn.execute(
                "UPDATE users SET language = ? WHERE user_id = ?",
                (settings.language, int(user_id)),
            )
            await conn.commit()
        return await self.get_settings(user_id)

    async def set_blocked(self, user_id: int, blocked: bool = True) -> None:
        conn = self._require()
        async with self._write_lock:
            await conn.execute(
                "UPDATE users SET is_blocked = ? WHERE user_id = ?",
                (1 if blocked else 0, int(user_id)),
            )
            await conn.commit()

    async def delete_user(self, user_id: int) -> bool:
        """Erase a user, their settings and every usage event. Returns True if a user row existed."""
        conn = self._require()
        async with self._write_lock:
            await conn.execute("DELETE FROM usage_events WHERE user_id = ?", (int(user_id),))
            await conn.execute("DELETE FROM settings WHERE user_id = ?", (int(user_id),))
            cursor = await conn.execute("DELETE FROM users WHERE user_id = ?", (int(user_id),))
            await conn.commit()
            return cursor.rowcount > 0

    async def all_user_ids(self, include_blocked: bool = False) -> list[int]:
        conn = self._require()
        query = "SELECT user_id FROM users"
        if not include_blocked:
            query += " WHERE is_blocked = 0"
        query += " ORDER BY user_id"
        cursor = await conn.execute(query)
        rows = await cursor.fetchall()
        return [int(row["user_id"]) for row in rows]

    # -- usage --------------------------------------------------------------
    async def record_usage(
        self,
        user_id: int,
        action: str,
        files: int = 0,
        bytes_in: int = 0,
        bytes_out: int = 0,
    ) -> None:
        conn = self._require()
        async with self._write_lock:
            await conn.execute(
                """
                INSERT INTO usage_events (user_id, action, files, bytes_in, bytes_out, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (int(user_id), action, int(files), int(bytes_in), int(bytes_out), iso_now()),
            )
            await conn.commit()

    async def count_files_today(self, user_id: int, day: str | None = None) -> int:
        conn = self._require()
        day = day or today_utc()
        cursor = await conn.execute(
            """
            SELECT COALESCE(SUM(files), 0) AS total
            FROM usage_events
            WHERE user_id = ? AND action != 'inspect' AND substr(created_at, 1, 10) = ?
            """,
            (int(user_id), day),
        )
        row = await cursor.fetchone()
        return int(row["total"]) if row else 0

    async def stats(self) -> Stats:
        conn = self._require()
        today = today_utc()

        async def scalar(query: str, params: tuple = ()) -> int:
            cursor = await conn.execute(query, params)
            row = await cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else 0

        return Stats(
            total_users=await scalar("SELECT COUNT(*) FROM users"),
            active_today=await scalar(
                "SELECT COUNT(*) FROM users WHERE substr(last_seen_at, 1, 10) = ?", (today,)
            ),
            blocked_users=await scalar("SELECT COUNT(*) FROM users WHERE is_blocked = 1"),
            total_files=await scalar(
                "SELECT COALESCE(SUM(files), 0) FROM usage_events WHERE action != 'inspect'"
            ),
            total_bytes_in=await scalar("SELECT COALESCE(SUM(bytes_in), 0) FROM usage_events"),
            total_bytes_out=await scalar("SELECT COALESCE(SUM(bytes_out), 0) FROM usage_events"),
            cleans=await scalar("SELECT COUNT(*) FROM usage_events WHERE action = 'clean'"),
            inspections=await scalar("SELECT COUNT(*) FROM usage_events WHERE action = 'inspect'"),
            batches=await scalar(
                "SELECT COUNT(*) FROM usage_events WHERE action IN ('batch_album', 'batch_zip')"
            ),
        )

    # -- runtime flags ------------------------------------------------------
    async def set_flag(self, key: str, value: str) -> None:
        conn = self._require()
        async with self._write_lock:
            await conn.execute(
                "INSERT INTO runtime_flags (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            await conn.commit()

    async def get_flag(self, key: str, default: str | None = None) -> str | None:
        conn = self._require()
        cursor = await conn.execute("SELECT value FROM runtime_flags WHERE key = ?", (key,))
        row = await cursor.fetchone()
        return row["value"] if row else default
