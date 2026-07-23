from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """仅保存运行时配置；令牌永远不写入该对象之外的持久化位置。"""

    data_dir: Path
    ui_token: str
    core_token: str
    host: str = "127.0.0.1"
    port: int = 0
    api_version: str = "v1"
    app_version: str = "0.1.0"
    emit_ready: bool = False
    test_mode: bool = False
    allowed_origins: tuple[str, ...] = (
        "tauri://localhost",
        "http://tauri.localhost",
        "http://localhost:1420",
        "http://127.0.0.1:1420",
    )

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: Path | None = None,
        test_mode: bool | None = None,
    ) -> "Settings":
        configured_data_dir = data_dir or Path(
            os.environ.get("ACADEMY_DATA_DIR", ".academy-data")
        )
        configured_test_mode = (
            test_mode
            if test_mode is not None
            else os.environ.get("ACADEMY_TEST_MODE", "0") == "1"
        )
        configured_origins = cls.allowed_origins
        raw_origins = os.environ.get("ACADEMY_ALLOWED_ORIGINS", "")
        if raw_origins:
            configured_origins = tuple(
                origin.strip() for origin in raw_origins.split(",") if origin.strip()
            )
        return cls(
            data_dir=configured_data_dir.resolve(),
            ui_token=os.environ.get("ACADEMY_UI_TOKEN") or secrets.token_hex(32),
            core_token=os.environ.get("ACADEMY_CORE_TOKEN") or secrets.token_hex(32),
            host=os.environ.get("ACADEMY_HOST", "127.0.0.1"),
            port=int(os.environ.get("ACADEMY_PORT", "0")),
            api_version=os.environ.get("ACADEMY_API_VERSION", "v1"),
            app_version=os.environ.get("ACADEMY_APP_VERSION", "0.1.0"),
            emit_ready=os.environ.get("ACADEMY_EMIT_READY", "0") == "1",
            test_mode=configured_test_mode,
            allowed_origins=configured_origins,
        )
