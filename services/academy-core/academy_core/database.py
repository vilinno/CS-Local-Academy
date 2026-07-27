from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from contextlib import closing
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
    packaged_root = getattr(sys, "_MEIPASS", None)
    service_root = (
        Path(packaged_root)
        if isinstance(packaged_root, str)
        else Path(__file__).resolve().parents[1]
    )
    config = Config(str(service_root / "alembic.ini"))
    config.set_main_option("script_location", str(service_root / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")
    return config


def configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    """Apply the required SQLite safety settings to every application or migration connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA busy_timeout = 5000")
        cursor.execute("PRAGMA synchronous = FULL")
    finally:
        cursor.close()


def configure_sqlite_engine(engine: Engine) -> Engine:
    event.listen(engine, "connect", configure_sqlite_connection)
    return engine


def _sqlite_backup(source_path: Path, backup_path: Path) -> None:
    with closing(sqlite3.connect(source_path)) as source, closing(sqlite3.connect(backup_path)) as destination:
        source.backup(destination)


def _remove_sqlite_sidecars(database_path: Path) -> None:
    for path in (
        database_path.with_name(f"{database_path.name}-wal"),
        database_path.with_name(f"{database_path.name}-shm"),
        database_path.with_name(f"{database_path.name}-journal"),
    ):
        path.unlink(missing_ok=True)


def _remove_sqlite_files(database_path: Path) -> None:
    database_path.unlink(missing_ok=True)
    _remove_sqlite_sidecars(database_path)


def _restore_sqlite_backup(backup_path: Path, database_path: Path) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{database_path.name}.restore-",
        suffix=".tmp",
        dir=database_path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        _sqlite_backup(backup_path, temporary_path)
        with closing(sqlite3.connect(temporary_path)) as restored:
            if restored.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise RuntimeError("migration backup integrity check failed")
            if restored.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("migration backup foreign key check failed")
        _remove_sqlite_sidecars(database_path)
        os.replace(temporary_path, database_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def initialize_database(database_path: Path) -> tuple[Engine, DatabaseInfo]:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    database_existed = database_path.is_file()
    migration_backup: Path | None = None
    if database_existed:
        descriptor, backup_name = tempfile.mkstemp(
            prefix=f".{database_path.name}.pre-migration-",
            suffix=".db",
            dir=database_path.parent,
        )
        os.close(descriptor)
        migration_backup = Path(backup_name)
        _sqlite_backup(database_path, migration_backup)

    engine = configure_sqlite_engine(
        create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
            future=True,
        )
    )

    with engine.begin() as connection:
        if wal_supported():
            connection.execute(text("PRAGMA journal_mode = WAL"))
        else:
            connection.execute(text("PRAGMA journal_mode = DELETE"))
    try:
        command.upgrade(_alembic_config(database_path), "head")
    except Exception:
        engine.dispose()
        if migration_backup:
            _restore_sqlite_backup(migration_backup, database_path)
        elif not database_existed:
            _remove_sqlite_files(database_path)
        raise
    finally:
        if migration_backup:
            migration_backup.unlink(missing_ok=True)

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
