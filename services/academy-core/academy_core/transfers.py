from __future__ import annotations

import hashlib
import os
import secrets
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class TransferItem:
    name: str
    category: str
    content_hash: str
    size_bytes: int
    staging_path: Path


class TransferPreviewManager:
    """不可变 preview/staging 验证器；密钥和原始模型输出不进入此对象。"""

    def __init__(self, staging_dir: Path):
        self.staging_dir = staging_dir
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self.previews: dict[str, dict] = {}

    def create(
        self,
        *,
        purpose: str,
        provider: str,
        model: str,
        items: list[tuple[str, str, bytes]],
        ttl_seconds: int = 300,
    ) -> dict:
        preview_id = str(uuid.uuid4())
        item_records = []
        for name, category, content in items:
            item_id = secrets.token_hex(16)
            path = self.staging_dir / item_id
            with tempfile.NamedTemporaryFile(
                dir=self.staging_dir,
                prefix=f".{item_id}.",
                delete=False,
            ) as temporary:
                temporary.write(content)
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary_path = Path(temporary.name)
            os.replace(temporary_path, path)
            digest = hashlib.sha256(content).hexdigest()
            item_records.append(
                {
                    "name": name,
                    "category": category,
                    "content_hash": digest,
                    "size_bytes": len(content),
                    "staging_path": str(path),
                }
            )
        manifest = {"purpose": purpose, "provider": provider, "model": model, "items": item_records}
        manifest_hash = hashlib.sha256(
            __import__("json").dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        preview = {
            "id": preview_id,
            "purpose": purpose,
            "provider": provider,
            "model": model,
            "manifest": manifest,
            "manifest_hash": manifest_hash,
            "status": "draft",
            "created_at": _now().isoformat(),
            "expires_at": (_now() + timedelta(seconds=ttl_seconds)).isoformat(),
            "nonce": secrets.token_hex(16),
        }
        self.previews[preview_id] = preview
        return self.public_view(preview)

    def approve(self, preview_id: str) -> dict:
        preview = self.previews[preview_id]
        self._ensure_live(preview)
        if preview["status"] != "draft":
            raise ValueError("preview is not draft")
        preview["status"] = "approved"
        preview["approved_at"] = _now().isoformat()
        return self.public_view(preview)

    def consume(self, preview_id: str, *, provider: str, model: str, current_manifest_hash: str) -> list[bytes]:
        preview = self.previews[preview_id]
        self._ensure_live(preview)
        if preview["status"] != "approved":
            raise ValueError("preview is not approved")
        if preview["provider"] != provider or preview["model"] != model:
            raise ValueError("provider or model changed")
        if preview["manifest_hash"] != current_manifest_hash:
            preview["status"] = "invalidated"
            raise ValueError("transfer preview content changed")
        contents: list[bytes] = []
        for item in preview["manifest"]["items"]:
            try:
                content = Path(item["staging_path"]).read_bytes()
            except OSError as exc:
                preview["status"] = "invalidated"
                raise ValueError("transfer preview staging missing") from exc
            if len(content) != item["size_bytes"] or hashlib.sha256(content).hexdigest() != item["content_hash"]:
                preview["status"] = "invalidated"
                raise ValueError("transfer preview staging changed")
            contents.append(content)
        preview["status"] = "consumed"
        preview["consumed_at"] = _now().isoformat()
        return contents

    @staticmethod
    def public_view(preview: dict) -> dict:
        value = {key: item for key, item in preview.items() if key not in {"nonce"}}
        value["manifest"] = {
            "purpose": preview["manifest"]["purpose"],
            "provider": preview["manifest"]["provider"],
            "model": preview["manifest"]["model"],
            "items": [
                {key: item[key] for key in ("name", "category", "content_hash", "size_bytes")}
                for item in preview["manifest"]["items"]
            ],
        }
        return value

    @staticmethod
    def _ensure_live(preview: dict) -> None:
        if datetime.fromisoformat(preview["expires_at"]) <= _now():
            preview["status"] = "expired"
            raise ValueError("transfer preview expired")
