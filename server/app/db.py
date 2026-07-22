from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from .settings import settings


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS plans (
                    id TEXT PRIMARY KEY,
                    cache_key TEXT UNIQUE NOT NULL,
                    query TEXT NOT NULL,
                    software TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    architecture TEXT NOT NULL,
                    markdown TEXT NOT NULL,
                    script TEXT NOT NULL DEFAULT '',
                    script_shell TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL,
                    ai_model TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    use_count INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    id TEXT PRIMARY KEY,
                    plan_id TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    rating TEXT NOT NULL CHECK(rating IN ('effective', 'ineffective')),
                    comment TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'new',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(plan_id) REFERENCES plans(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS clients (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    architecture TEXT NOT NULL,
                    app_version TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS version_cache (
                    cache_key TEXT PRIMARY KEY,
                    software TEXT NOT NULL,
                    source TEXT NOT NULL,
                    versions_json TEXT NOT NULL,
                    stable TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_plans_created ON plans(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at DESC);
                """
            )

    def fetch_one(self, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(query, params).fetchone()
            return dict(row) if row else None

    def fetch_all(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(query, params).fetchall()]

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> None:
        with self.connect() as connection:
            connection.execute(query, params)

    def get_version_cache(self, cache_key: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM version_cache WHERE cache_key = ? AND expires_at > ?",
            (cache_key, now_iso()),
        )
        if row:
            row["versions"] = json.loads(row.pop("versions_json"))
        return row

    def set_version_cache(
        self,
        cache_key: str,
        software: str,
        source: str,
        versions: list[str],
        stable: str,
        expires_at: str,
    ) -> None:
        timestamp = now_iso()
        self.execute(
            """
            INSERT INTO version_cache(cache_key, software, source, versions_json, stable, fetched_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
              source=excluded.source, versions_json=excluded.versions_json,
              stable=excluded.stable, fetched_at=excluded.fetched_at, expires_at=excluded.expires_at
            """,
            (cache_key, software, source, json.dumps(versions), stable, timestamp, expires_at),
        )


db = Database(settings.resolved_database_path)

