from __future__ import annotations

import hashlib
import json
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
    staging_name: str


class TransferPreviewManager:
    """不可变 preview/staging 验证器；密钥和原始模型输出不进入此对象。"""

    def __init__(self, staging_dir: Path):
        self.staging_dir = staging_dir
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self.previews: dict[str, dict] = {}
        self._load()
        self._remove_unreferenced_files()

    def _metadata_path(self, preview_id: str) -> Path:
        return self.staging_dir / f"{preview_id}.preview.json"

    def _load(self) -> None:
        for metadata_path in self.staging_dir.glob("*.preview.json"):
            try:
                preview = json.loads(metadata_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if (
                isinstance(preview, dict)
                and preview.get("id") == metadata_path.name.removesuffix(".preview.json")
                and isinstance(preview.get("manifest"), dict)
            ):
                self.previews[preview["id"]] = preview

    def _persist(self, preview: dict) -> None:
        metadata_path = self._metadata_path(preview["id"])
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{preview['id']}.",
            suffix=".tmp",
            dir=self.staging_dir,
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(preview, handle, ensure_ascii=False, sort_keys=True, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, metadata_path)
        finally:
            Path(temporary_name).unlink(missing_ok=True)

    def _remove_unreferenced_files(self) -> None:
        referenced = {
            item.get("staging_name")
            for preview in self.previews.values()
            for item in preview.get("manifest", {}).get("items", [])
        }
        metadata_files = {self._metadata_path(preview_id).name for preview_id in self.previews}
        for candidate in self.staging_dir.iterdir():
            if not candidate.is_file():
                continue
            if candidate.name in referenced or candidate.name in metadata_files:
                continue
            candidate.unlink(missing_ok=True)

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
            staging_name = f"{preview_id}-{item_id}.bin"
            path = self.staging_dir / staging_name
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
                    "staging_name": staging_name,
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
        self._persist(preview)
        return self.public_view(preview)

    def approve(self, preview_id: str) -> dict:
        preview = self.previews[preview_id]
        self._ensure_live(preview)
        if preview["status"] != "draft":
            raise ValueError("preview is not draft")
        preview["status"] = "approved"
        preview["approved_at"] = _now().isoformat()
        self._persist(preview)
        return self.public_view(preview)

    def consume(self, preview_id: str, *, provider: str, model: str, current_manifest_hash: str) -> list[bytes]:
        preview = self.previews[preview_id]
        self._ensure_live(preview)
        if preview["status"] != "approved":
            raise ValueError("preview is not approved")
        if preview["provider"] != provider or preview["model"] != model:
            self._invalidate(preview)
            raise ValueError("provider or model changed")
        if preview["manifest_hash"] != current_manifest_hash:
            self._invalidate(preview)
            raise ValueError("transfer preview content changed")
        contents = self._verified_contents(preview)
        preview["status"] = "consumed"
        preview["consumed_at"] = _now().isoformat()
        self._persist(preview)
        return contents

    def inspect_approved(self, preview_id: str) -> list[bytes]:
        """在原子消费前校验并读取 staging，用于检查源内容是否已变化。"""
        preview = self.previews[preview_id]
        self._ensure_live(preview)
        if preview["status"] != "approved":
            raise ValueError("preview is not approved")
        return self._verified_contents(preview)

    def _verified_contents(self, preview: dict) -> list[bytes]:
        contents: list[bytes] = []
        for item in preview["manifest"]["items"]:
            try:
                content = (self.staging_dir / item["staging_name"]).read_bytes()
            except OSError as exc:
                self._invalidate(preview)
                raise ValueError("transfer preview staging missing") from exc
            if len(content) != item["size_bytes"] or hashlib.sha256(content).hexdigest() != item["content_hash"]:
                self._invalidate(preview)
                raise ValueError("transfer preview staging changed")
            contents.append(content)
        return contents

    def get_public(self, preview_id: str) -> dict | None:
        preview = self.previews.get(preview_id)
        return self.public_view(preview) if preview else None

    def invalidate(self, preview_id: str) -> dict:
        preview = self.previews[preview_id]
        if preview["status"] not in {"draft", "approved"}:
            raise ValueError("preview cannot be invalidated")
        self._invalidate(preview)
        return self.public_view(preview)

    def expire_due(self) -> list[dict]:
        expired: list[dict] = []
        for preview in list(self.previews.values()):
            if preview["status"] not in {"draft", "approved"}:
                continue
            if datetime.fromisoformat(preview["expires_at"]) <= _now():
                preview["status"] = "expired"
                preview["expired_at"] = _now().isoformat()
                self._persist(preview)
                expired.append(self.public_view(preview))
        return expired

    def reconcile(self, durable_previews: list[dict]) -> list[dict]:
        """Reconcile private staging metadata with the public durable ledger after restart."""
        updates: list[dict] = []
        durable_ids = {preview["id"] for preview in durable_previews}
        for public in durable_previews:
            preview_id = public["id"]
            private = self.previews.get(preview_id)
            if public.get("status") in {"draft", "approved"}:
                if private is None:
                    updates.append(
                        {
                            "id": preview_id,
                            "status": "invalidated",
                            "invalidated_at": _now().isoformat(),
                        }
                    )
                elif private.get("status") != public.get("status"):
                    update = self.public_view(private)
                    updates.append(update)
                    if private.get("status") in {"consumed", "expired", "invalidated"}:
                        self.finalize(preview_id)
            elif private is not None:
                self.finalize(preview_id)
        for preview_id in set(self.previews) - durable_ids:
            self.finalize(preview_id)
        return updates

    def finalize(self, preview_id: str) -> None:
        preview = self.previews.pop(preview_id, None)
        if preview:
            for item in preview.get("manifest", {}).get("items", []):
                staging_name = item.get("staging_name")
                if isinstance(staging_name, str):
                    (self.staging_dir / staging_name).unlink(missing_ok=True)
        self._metadata_path(preview_id).unlink(missing_ok=True)

    def finalize_all_terminal(self) -> None:
        for preview_id, preview in list(self.previews.items()):
            if preview.get("status") in {"consumed", "expired", "invalidated"}:
                self.finalize(preview_id)

    def _invalidate(self, preview: dict) -> None:
        preview["status"] = "invalidated"
        preview["invalidated_at"] = _now().isoformat()
        self._persist(preview)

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

    def _ensure_live(self, preview: dict) -> None:
        if datetime.fromisoformat(preview["expires_at"]) <= _now():
            preview["status"] = "expired"
            preview["expired_at"] = _now().isoformat()
            self._persist(preview)
            raise ValueError("transfer preview expired")
