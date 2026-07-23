from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine


WAL_MINIMUMS = ((3, 51, 3), (3, 50, 7), (3, 44, 6))


def sqlite_version_tuple(value: str | None = None) -> tuple[int, int, int]:
    raw = value or sqlite3.sqlite_version
    parts = raw.split(".")
    values = [int(part) for part in parts[:3]]
    return tuple((values + [0, 0, 0])[:3])  # type: ignore[return-value]


def wal_supported(value: str | None = None) -> bool:
    version = sqlite_version_tuple(value)
    return version >= WAL_MINIMUMS[0] or version in WAL_MINIMUMS[1:]


@dataclass(frozen=True)
class DatabaseInfo:
    path: Path
    sqlite_version: str
    journal_mode: str
    wal_supported: bool


def _alembic_config(database_path: Path) -> Config:
    service_root = Path(__file__).resolve().parents[1]
    config = Config(str(service_root / "alembic.ini"))
    config.set_main_option("script_location", str(service_root / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")
    return config


def initialize_database(database_path: Path) -> tuple[Engine, DatabaseInfo]:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{database_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA busy_timeout = 5000")
            cursor.execute("PRAGMA synchronous = FULL")
        finally:
            cursor.close()

    with engine.begin() as connection:
        if wal_supported():
            connection.execute(text("PRAGMA journal_mode = WAL"))
        else:
            connection.execute(text("PRAGMA journal_mode = DELETE"))
    command.upgrade(_alembic_config(database_path), "head")
    with engine.connect() as connection:
        version = connection.execute(text("select sqlite_version()"))
        sqlite_version = str(version.scalar_one())
        journal_mode = str(connection.execute(text("PRAGMA journal_mode")).scalar_one())
    return engine, DatabaseInfo(
        path=database_path,
        sqlite_version=sqlite_version,
        journal_mode=journal_mode,
        wal_supported=wal_supported(sqlite_version),
    )
