from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy import create_engine

from academy_core import database
from academy_core.config import Settings
from academy_core.database import (
    configure_sqlite_engine,
    initialize_database,
    sqlite_version_tuple,
    wal_supported,
)
from academy_core.main import create_app


def test_sqlite_version_gate_accepts_only_fixed_versions():
    assert sqlite_version_tuple("3.51.3") == (3, 51, 3)
    assert wal_supported("3.51.3")
    assert wal_supported("3.50.7")
    assert wal_supported("3.44.6")
    assert not wal_supported("3.51.2")
    assert not wal_supported("3.43.9")


def test_runtime_sqlite_version_is_visible():
    assert len(sqlite3.sqlite_version.split(".")) >= 2


def test_every_database_connection_receives_required_pragmas(tmp_path):
    engine, _ = initialize_database(tmp_path / "academy.db")
    try:
        with engine.connect() as first, engine.connect() as second:
            for connection in (first, second):
                assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
                assert connection.execute(text("PRAGMA busy_timeout")).scalar_one() == 5000
                assert connection.execute(text("PRAGMA synchronous")).scalar_one() == 2
    finally:
        engine.dispose()


def test_migration_engine_factory_receives_required_pragmas(tmp_path):
    engine = configure_sqlite_engine(
        create_engine(
            f"sqlite:///{(tmp_path / 'migration.db').as_posix()}",
            future=True,
        )
    )
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
            assert connection.execute(text("PRAGMA busy_timeout")).scalar_one() == 5000
            assert connection.execute(text("PRAGMA synchronous")).scalar_one() == 2
    finally:
        engine.dispose()


@pytest.mark.parametrize(("supported", "expected"), [(True, "wal"), (False, "delete")])
def test_database_journal_mode_follows_runtime_version_gate(tmp_path, monkeypatch, supported, expected):
    monkeypatch.setattr(database, "wal_supported", lambda _value=None: supported)
    engine, info = initialize_database(tmp_path / f"{expected}.db")
    try:
        assert info.journal_mode.lower() == expected
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA journal_mode")).scalar_one().lower() == expected
    finally:
        engine.dispose()


def test_migration_failure_restores_pre_migration_database(tmp_path, monkeypatch):
    database_path = tmp_path / "academy.db"
    with closing(sqlite3.connect(database_path)) as connection:
        connection.execute("CREATE TABLE marker (value TEXT NOT NULL)")
        connection.execute("INSERT INTO marker VALUES ('before')")
        connection.commit()

    def fail_after_mutation(_config, _revision):
        with closing(sqlite3.connect(database_path)) as connection:
            connection.execute("UPDATE marker SET value = 'during'")
            connection.execute("CREATE TABLE partial_migration (id INTEGER)")
            connection.commit()
        raise RuntimeError("migration failed")

    monkeypatch.setattr(database.command, "upgrade", fail_after_mutation)
    with pytest.raises(RuntimeError, match="migration failed"):
        initialize_database(database_path)

    with closing(sqlite3.connect(database_path)) as restored:
        assert restored.execute("SELECT value FROM marker").fetchone() == ("before",)
        assert restored.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='partial_migration'"
        ).fetchone() == (0,)
        assert restored.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert not list(tmp_path.glob(".academy.db.pre-migration-*.db"))


def test_runtime_initialization_failure_never_emits_ready(tmp_path, monkeypatch, capsys):
    def fail_initialization(_database_path):
        raise RuntimeError("migration failed")

    monkeypatch.setattr("academy_core.main.initialize_database", fail_initialization)
    settings = Settings.from_env(data_dir=tmp_path / "data", test_mode=True)
    settings = Settings(**{**settings.__dict__, "emit_ready": True})
    app = create_app(settings)

    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "unhealthy", "api_version": "v1"}

    assert '"event":"ready"' not in capsys.readouterr().out


def test_app_lifespan_disposes_database_before_data_file_removal(tmp_path):
    settings = Settings.from_env(data_dir=tmp_path / "restartable", test_mode=True)
    app = create_app(settings)
    database_path = settings.data_dir / "academy.db"

    with TestClient(app) as client:
        assert client.get("/healthz").json()["status"] == "ready"

    assert app.state.runtime.ready is False
    database_path.unlink()
    assert not database_path.exists()
