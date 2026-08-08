from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from sqlalchemy import Engine, text


MAX_DOCUMENT_BYTES = 100 * 1024 * 1024
MAX_EXTRACTED_TEXT_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 2_000
MAX_LOCATOR_CHARS = 64_000
MAX_LOCATORS = 4_000
TEXT_LINES_PER_LOCATOR = 120
SEARCH_RESULT_LIMIT = 50

MIME_BY_SUFFIX = {
    ".pdf": "application/pdf",
    ".md": "text/markdown",
    ".txt": "text/plain",
}


class MaterialsRejected(ValueError):
    pass


class MaterialsNotFound(ValueError):
    pass


class MaterialsConflict(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _public_row(row: Any) -> dict[str, Any]:
    value = dict(row._mapping)
    value.pop("file_record_id", None)
    for key, item in tuple(value.items()):
        if isinstance(item, datetime):
            normalized = item if item.tzinfo else item.replace(tzinfo=timezone.utc)
            value[key] = normalized.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        elif key.endswith("_at") and isinstance(item, str):
            try:
                parsed = datetime.fromisoformat(item.replace("Z", "+00:00"))
            except ValueError:
                continue
            normalized = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            value[key] = normalized.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalize_extracted_text(value: str) -> str:
    return value.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()


def _safe_title(value: str) -> str:
    normalized = " ".join(value.replace("\x00", "").split())
    if not normalized:
        raise MaterialsRejected("教材标题不能为空。")
    return normalized[:255]


def _line_chunks(
    lines: list[str],
    *,
    start_line: int,
    label: str,
    locator_type: str,
) -> list[dict[str, Any]]:
    locators: list[dict[str, Any]] = []
    chunk: list[str] = []
    chunk_start = start_line
    current_chars = 0
    for offset, line in enumerate(lines):
        next_chars = current_chars + len(line) + 1
        if chunk and (
            len(chunk) >= TEXT_LINES_PER_LOCATOR or next_chars > MAX_LOCATOR_CHARS
        ):
            part = len(locators) + 1
            content = "\n".join(chunk).strip()
            locators.append(
                {
                    "locator_type": locator_type,
                    "label": label if part == 1 else f"{label}（续 {part}）",
                    "position_start": chunk_start,
                    "position_end": chunk_start + len(chunk) - 1,
                    "content_text": content,
                }
            )
            chunk = []
            chunk_start = start_line + offset
            current_chars = 0
        chunk.append(line)
        current_chars += len(line) + 1
    if chunk:
        part = len(locators) + 1
        locators.append(
            {
                "locator_type": locator_type,
                "label": label if part == 1 else f"{label}（续 {part}）",
                "position_start": chunk_start,
                "position_end": chunk_start + len(chunk) - 1,
                "content_text": "\n".join(chunk).strip(),
            }
        )
    return locators


def _markdown_locators(value: str) -> list[dict[str, Any]]:
    lines = value.splitlines() or [""]
    heading = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
    sections: list[tuple[str, int, list[str]]] = []
    current_label = "开头"
    current_start = 1
    current_lines: list[str] = []
    for index, line in enumerate(lines, start=1):
        match = heading.match(line)
        if match and current_lines:
            sections.append((current_label, current_start, current_lines))
            current_label = _safe_title(match.group(2))
            current_start = index
            current_lines = [line]
        elif match:
            current_label = _safe_title(match.group(2))
            current_start = index
            current_lines = [line]
        else:
            current_lines.append(line)
    if current_lines:
        sections.append((current_label, current_start, current_lines))

    locators: list[dict[str, Any]] = []
    for label, start, section_lines in sections:
        locators.extend(
            _line_chunks(
                section_lines,
                start_line=start,
                label=label,
                locator_type="section",
            )
        )
    return locators


def _text_locators(value: str) -> list[dict[str, Any]]:
    lines = value.splitlines() or [""]
    locators: list[dict[str, Any]] = []
    for chunk_index in range(0, len(lines), TEXT_LINES_PER_LOCATOR):
        chunk = lines[chunk_index : chunk_index + TEXT_LINES_PER_LOCATOR]
        start = chunk_index + 1
        locators.extend(
            _line_chunks(
                chunk,
                start_line=start,
                label=f"第 {start}—{start + len(chunk) - 1} 行",
                locator_type="line_range",
            )
        )
    return locators


def _pdf_locators(path: Path) -> tuple[list[dict[str, Any]], int]:
    try:
        with path.open("rb") as stream:
            reader = PdfReader(stream, strict=False)
            if reader.is_encrypted:
                raise MaterialsRejected("暂不支持需要密码的 PDF。")
            page_count = len(reader.pages)
            if page_count > MAX_PDF_PAGES:
                raise MaterialsRejected("PDF 页数超过本地索引上限。")
            locators = []
            extracted_bytes = 0
            for index, page in enumerate(reader.pages, start=1):
                content = _normalize_extracted_text(page.extract_text() or "")
                encoded_size = len(content.encode("utf-8"))
                extracted_bytes += encoded_size
                if extracted_bytes > MAX_EXTRACTED_TEXT_BYTES:
                    raise MaterialsRejected("PDF 可提取文本超过本地索引上限。")
                locators.append(
                    {
                        "locator_type": "page",
                        "label": f"第 {index} 页",
                        "position_start": index,
                        "position_end": index,
                        "content_text": content,
                    }
                )
    except MaterialsRejected:
        raise
    except Exception as exc:
        raise MaterialsRejected("PDF 无法安全读取或索引。") from exc
    return locators, page_count


def _extract_locators(path: Path, suffix: str) -> tuple[list[dict[str, Any]], int | None]:
    if suffix == ".pdf":
        locators, page_count = _pdf_locators(path)
    else:
        try:
            value = _normalize_extracted_text(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as exc:
            raise MaterialsRejected("Markdown 或纯文本教材必须是 UTF-8。") from exc
        if len(value.encode("utf-8")) > MAX_EXTRACTED_TEXT_BYTES:
            raise MaterialsRejected("教材文本超过本地索引上限。")
        locators = _markdown_locators(value) if suffix == ".md" else _text_locators(value)
        page_count = None
    if len(locators) > MAX_LOCATORS:
        raise MaterialsRejected("教材定位片段数量超过本地索引上限。")
    return locators, page_count


def _copy_with_hash(source: Path, destination: Path) -> tuple[int, str]:
    before = source.stat()
    if before.st_size <= 0 or before.st_size > MAX_DOCUMENT_BYTES:
        raise MaterialsRejected("教材文件为空或超过 100 MiB 上限。")
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as reader, destination.open("xb") as writer:
        while chunk := reader.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_DOCUMENT_BYTES:
                raise MaterialsRejected("教材文件超过 100 MiB 上限。")
            digest.update(chunk)
            writer.write(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    after = source.stat()
    if (
        before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or size != before.st_size
    ):
        raise MaterialsRejected("教材在导入期间发生变化，请重新选择。")
    return size, digest.hexdigest()


class MaterialsService:
    """管理本地教材副本、可检索定位片段与 Markdown 学习笔记。"""

    def __init__(self, engine: Engine, data_dir: Path):
        self.engine = engine
        self.data_dir = data_dir.resolve()
        self.documents_dir = self.data_dir / "user-documents"
        self.documents_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _require_reference(connection: Any, table: str, value: str | None) -> None:
        if value is None:
            return
        allowed = {
            "courses": "id",
            "learning_sessions": "id",
            "lab_workspaces": "id",
        }
        column = allowed.get(table)
        if column is None:
            raise RuntimeError("unsupported reference table")
        exists = connection.execute(
            text(f"SELECT 1 FROM {table} WHERE {column} = :value"),
            {"value": value},
        ).first()
        if not exists:
            raise MaterialsConflict("关联的本地学习对象不存在。")

    def import_document(
        self,
        source_path: Path,
        *,
        course_id: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        try:
            source = source_path.resolve(strict=True)
        except OSError as exc:
            raise MaterialsRejected("教材文件无法读取。") from exc
        suffix = source.suffix.lower()
        mime_type = MIME_BY_SUFFIX.get(suffix)
        if mime_type is None or source.is_symlink() or not source.is_file():
            raise MaterialsRejected("教材文件类型不受支持。")
        document_id = str(uuid.uuid4())
        file_record_id = str(uuid.uuid4())
        staging = self.documents_dir / f".{document_id}.staging"
        final = self.documents_dir / document_id
        staging.mkdir(parents=False, exist_ok=False)
        destination = staging / f"original{suffix}"
        moved = False
        try:
            size_bytes, digest = _copy_with_hash(source, destination)
            locators, page_count = _extract_locators(destination, suffix)
            status = (
                "ready"
                if any(locator["content_text"] for locator in locators)
                else "text_unavailable"
            )
            os.replace(staging, final)
            moved = True
            timestamp = _now()
            with self.engine.begin() as connection:
                self._require_reference(connection, "courses", course_id)
                connection.execute(
                    text(
                        """
                        INSERT INTO file_records
                        (id, category, relative_path, sha256, size_bytes, mime_type,
                         classification, immutable, created_at)
                        VALUES (:id, 'user_document', :relative_path, :sha256, :size_bytes,
                                :mime_type, 'L0_strict_local', 1, :created_at)
                        """
                    ),
                    {
                        "id": file_record_id,
                        "relative_path": f"user-documents/{document_id}/original{suffix}",
                        "sha256": digest,
                        "size_bytes": size_bytes,
                        "mime_type": mime_type,
                        "created_at": timestamp,
                    },
                )
                connection.execute(
                    text(
                        """
                        INSERT INTO user_documents
                        (id, file_record_id, course_id, title, source_name, mime_type,
                         status, page_count, locator_count, created_at, updated_at)
                        VALUES (:id, :file_record_id, :course_id, :title, :source_name,
                                :mime_type, :status, :page_count, :locator_count,
                                :created_at, :updated_at)
                        """
                    ),
                    {
                        "id": document_id,
                        "file_record_id": file_record_id,
                        "course_id": course_id,
                        "title": _safe_title(title or source.stem),
                        "source_name": source.name[:255],
                        "mime_type": mime_type,
                        "status": status,
                        "page_count": page_count,
                        "locator_count": len(locators),
                        "created_at": timestamp,
                        "updated_at": timestamp,
                    },
                )
                for sort_order, locator in enumerate(locators):
                    content = locator["content_text"]
                    connection.execute(
                        text(
                            """
                            INSERT INTO document_locators
                            (id, document_id, locator_type, label, position_start,
                             position_end, content_text, content_hash, sort_order, created_at)
                            VALUES (:id, :document_id, :locator_type, :label, :position_start,
                                    :position_end, :content_text, :content_hash,
                                    :sort_order, :created_at)
                            """
                        ),
                        {
                            "id": str(uuid.uuid4()),
                            "document_id": document_id,
                            "locator_type": locator["locator_type"],
                            "label": locator["label"][:255],
                            "position_start": locator["position_start"],
                            "position_end": locator["position_end"],
                            "content_text": content,
                            "content_hash": _hash_text(content),
                            "sort_order": sort_order,
                            "created_at": timestamp,
                        },
                    )
        except Exception:
            if moved:
                shutil.rmtree(final, ignore_errors=True)
            else:
                shutil.rmtree(staging, ignore_errors=True)
            raise
        return self.document(document_id)

    def documents(
        self,
        *,
        query: str | None = None,
        course_id: str | None = None,
    ) -> list[dict[str, Any]]:
        normalized_query = (query or "").strip()
        if len(normalized_query) > 200:
            raise MaterialsRejected("检索词超过长度限制。")
        where = ["(:course_id IS NULL OR d.course_id = :course_id)"]
        params: dict[str, Any] = {"course_id": course_id}
        if normalized_query:
            where.append(
                """
                (
                  instr(lower(d.title), lower(:query)) > 0
                  OR instr(lower(d.source_name), lower(:query)) > 0
                  OR EXISTS (
                    SELECT 1 FROM document_locators l
                    WHERE l.document_id = d.id
                      AND instr(lower(l.content_text), lower(:query)) > 0
                  )
                )
                """
            )
            params["query"] = normalized_query
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    f"""
                    SELECT d.*, f.sha256, f.size_bytes, c.title AS course_title
                    FROM user_documents d
                    JOIN file_records f ON f.id = d.file_record_id
                    LEFT JOIN courses c ON c.id = d.course_id
                    WHERE {' AND '.join(where)}
                    ORDER BY d.created_at DESC, d.id
                    LIMIT 200
                    """
                ),
                params,
            ).all()
        return [_public_row(row) for row in rows]

    def document(self, document_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT d.*, f.sha256, f.size_bytes, c.title AS course_title
                    FROM user_documents d
                    JOIN file_records f ON f.id = d.file_record_id
                    LEFT JOIN courses c ON c.id = d.course_id
                    WHERE d.id = :id
                    """
                ),
                {"id": document_id},
            ).first()
        if not row:
            raise MaterialsNotFound("教材不存在。")
        return _public_row(row)

    def locators(
        self,
        document_id: str,
        *,
        query: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        self.document(document_id)
        normalized_query = (query or "").strip()
        if len(normalized_query) > 200:
            raise MaterialsRejected("检索词超过长度限制。")
        if offset < 0 or limit < 1 or limit > 200:
            raise MaterialsRejected("教材定位分页参数无效。")
        effective_limit = min(limit, SEARCH_RESULT_LIMIT) if normalized_query else limit
        where = ["document_id = :document_id"]
        params: dict[str, Any] = {
            "document_id": document_id,
            "limit": effective_limit,
            "offset": offset,
        }
        if normalized_query:
            where.append("instr(lower(content_text), lower(:query)) > 0")
            params["query"] = normalized_query
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    f"""
                    SELECT id, document_id, locator_type, label, position_start,
                           position_end, content_text, content_hash, sort_order, created_at
                    FROM document_locators
                    WHERE {' AND '.join(where)}
                    ORDER BY sort_order
                    LIMIT :limit OFFSET :offset
                    """
                ),
                params,
            ).all()
        return [_public_row(row) for row in rows]

    def learning_notes(self, *, course_id: str | None = None) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT n.*, c.title AS course_title
                    FROM learning_notes n
                    LEFT JOIN courses c ON c.id = n.course_id
                    WHERE :course_id IS NULL OR n.course_id = :course_id
                    ORDER BY n.updated_at DESC, n.id
                    """
                ),
                {"course_id": course_id},
            ).all()
        return [_public_row(row) for row in rows]

    def add_learning_note(
        self,
        *,
        title: str,
        body_markdown: str,
        course_id: str | None = None,
        unit_key: str | None = None,
        objective_key: str | None = None,
        session_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        normalized_body = body_markdown.strip()
        if not normalized_body:
            raise MaterialsRejected("学习笔记正文不能为空。")
        note_id = str(uuid.uuid4())
        timestamp = _now()
        with self.engine.begin() as connection:
            self._require_reference(connection, "courses", course_id)
            self._require_reference(connection, "learning_sessions", session_id)
            self._require_reference(connection, "lab_workspaces", workspace_id)
            connection.execute(
                text(
                    """
                    INSERT INTO learning_notes
                    (id, title, body_markdown, course_id, unit_key, objective_key,
                     session_id, workspace_id, version, created_at, updated_at)
                    VALUES (:id, :title, :body_markdown, :course_id, :unit_key,
                            :objective_key, :session_id, :workspace_id, 1,
                            :created_at, :updated_at)
                    """
                ),
                {
                    "id": note_id,
                    "title": _safe_title(title),
                    "body_markdown": normalized_body,
                    "course_id": course_id,
                    "unit_key": unit_key,
                    "objective_key": objective_key,
                    "session_id": session_id,
                    "workspace_id": workspace_id,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                },
            )
        return self.learning_note(note_id)

    def learning_note(self, note_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT n.*, c.title AS course_title
                    FROM learning_notes n
                    LEFT JOIN courses c ON c.id = n.course_id
                    WHERE n.id = :id
                    """
                ),
                {"id": note_id},
            ).first()
        if not row:
            raise MaterialsNotFound("学习笔记不存在。")
        return _public_row(row)

    def update_learning_note(
        self,
        note_id: str,
        *,
        expected_version: int,
        title: str,
        body_markdown: str,
        course_id: str | None = None,
        unit_key: str | None = None,
        objective_key: str | None = None,
        session_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        normalized_body = body_markdown.strip()
        if not normalized_body:
            raise MaterialsRejected("学习笔记正文不能为空。")
        timestamp = _now()
        with self.engine.begin() as connection:
            self._require_reference(connection, "courses", course_id)
            self._require_reference(connection, "learning_sessions", session_id)
            self._require_reference(connection, "lab_workspaces", workspace_id)
            result = connection.execute(
                text(
                    """
                    UPDATE learning_notes
                    SET title = :title,
                        body_markdown = :body_markdown,
                        course_id = :course_id,
                        unit_key = :unit_key,
                        objective_key = :objective_key,
                        session_id = :session_id,
                        workspace_id = :workspace_id,
                        version = version + 1,
                        updated_at = :updated_at
                    WHERE id = :id AND version = :expected_version
                    """
                ),
                {
                    "id": note_id,
                    "expected_version": expected_version,
                    "title": _safe_title(title),
                    "body_markdown": normalized_body,
                    "course_id": course_id,
                    "unit_key": unit_key,
                    "objective_key": objective_key,
                    "session_id": session_id,
                    "workspace_id": workspace_id,
                    "updated_at": timestamp,
                },
            )
            if result.rowcount != 1:
                exists = connection.execute(
                    text("SELECT 1 FROM learning_notes WHERE id = :id"),
                    {"id": note_id},
                ).first()
                if not exists:
                    raise MaterialsNotFound("学习笔记不存在。")
                raise MaterialsConflict("学习笔记已在其他位置更新，请刷新后重试。")
        return self.learning_note(note_id)
