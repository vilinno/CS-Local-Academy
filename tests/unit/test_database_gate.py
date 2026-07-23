from __future__ import annotations

import sqlite3

from sqlalchemy import text

from academy_core.database import initialize_database, sqlite_version_tuple, wal_supported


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
