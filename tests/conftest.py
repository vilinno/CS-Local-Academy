from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from academy_core.config import Settings
from academy_core.main import create_app


@pytest.fixture
def app(tmp_path: Path):
    return create_app(Settings.from_env(data_dir=tmp_path / "data", test_mode=True))


@pytest.fixture
def client(app):
    with TestClient(app) as value:
        yield value


@pytest.fixture
def tokens(app):
    settings = app.state.settings
    return settings.ui_token, settings.core_token
