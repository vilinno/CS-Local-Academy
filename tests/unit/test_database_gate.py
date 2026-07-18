from __future__ import annotations

import sqlite3

from academy_core.database import sqlite_version_tuple, wal_supported


def test_sqlite_version_gate_accepts_only_fixed_versions():
    assert sqlite_version_tuple("3.51.3") == (3, 51, 3)
    assert wal_supported("3.51.3")
    assert wal_supported("3.50.7")
    assert wal_supported("3.44.6")
    assert not wal_supported("3.51.2")
    assert not wal_supported("3.43.9")


def test_runtime_sqlite_version_is_visible():
    assert len(sqlite3.sqlite_version.split(".")) >= 2
