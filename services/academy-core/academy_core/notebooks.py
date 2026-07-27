from __future__ import annotations

import json
from typing import Any


NOTEBOOK_LAB_ID = "cs106a-u3-notebook-basics"
NOTEBOOK_FILENAME = "analysis.ipynb"
NOTEBOOK_RUNNER_IMAGE = "cs-academy-notebook-runner:0.1.0"
MAX_NOTEBOOK_BYTES = 512 * 1024
MAX_NOTEBOOK_CELLS = 50
MAX_CELL_SOURCE_CHARS = 64 * 1024
MAX_PUBLIC_OUTPUT_CHARS = 32 * 1024


STARTER_NOTEBOOK = {
    "cells": [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": [
                "# U3 Notebook 基础实验\n",
                "\n",
                "从第一格开始执行，观察列表推导式产生的平方数。",
            ],
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "numbers = [1, 2, 3, 4]\n",
                "squares = [value * value for value in numbers]\n",
                "squares",
            ],
        },
    ],
    "metadata": {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python", "version": "3.12"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}


class NotebookRejected(ValueError):
    pass


def _source_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "".join(value)
    raise NotebookRejected("Notebook cell source 必须是文本。")


def normalize_notebook_source(raw: bytes) -> bytes:
    """验证 Notebook 输入并移除全部旧输出。

    这里仅做宿主侧的确定性结构门控；实际执行仍由专用 Docker 镜像中的
    nbformat/nbclient 完成。
    """

    if not raw or len(raw) > MAX_NOTEBOOK_BYTES:
        raise NotebookRejected("Notebook 文件为空或超过大小限制。")
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NotebookRejected("Notebook 不是有效的 UTF-8 JSON。") from exc
    if not isinstance(document, dict) or document.get("nbformat") != 4:
        raise NotebookRejected("仅支持 nbformat 4。")
    cells = document.get("cells")
    if not isinstance(cells, list) or not 1 <= len(cells) <= MAX_NOTEBOOK_CELLS:
        raise NotebookRejected("Notebook cell 数量无效。")

    normalized_cells: list[dict[str, Any]] = []
    for cell in cells:
        if not isinstance(cell, dict):
            raise NotebookRejected("Notebook cell 结构无效。")
        cell_type = cell.get("cell_type")
        if cell_type not in {"markdown", "code"}:
            raise NotebookRejected("V1 仅允许 Markdown 与 code cell。")
        source = _source_text(cell.get("source", ""))
        if len(source) > MAX_CELL_SOURCE_CHARS:
            raise NotebookRejected("Notebook 单个 cell 超过大小限制。")
        normalized: dict[str, Any] = {
            "cell_type": cell_type,
            "metadata": {},
            "source": source,
        }
        if cell_type == "code":
            normalized["execution_count"] = None
            normalized["outputs"] = []
        normalized_cells.append(normalized)

    normalized_document = {
        "cells": normalized_cells,
        "metadata": STARTER_NOTEBOOK["metadata"],
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    return json.dumps(
        normalized_document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def sanitize_executed_notebook(raw: bytes) -> dict[str, Any]:
    """只保留可公开的纯文本输出；主动丢弃 HTML、JavaScript、SVG 和 widget。"""

    if not raw or len(raw) > 1024 * 1024:
        raise NotebookRejected("Notebook 结果为空或超过大小限制。")
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NotebookRejected("Notebook 结果不是有效 JSON。") from exc
    cells = document.get("cells") if isinstance(document, dict) else None
    if not isinstance(cells, list) or len(cells) > MAX_NOTEBOOK_CELLS:
        raise NotebookRejected("Notebook 结果 cell 数量无效。")

    output_chars = 0
    public_cells: list[dict[str, Any]] = []
    blocked_mime_types: set[str] = set()
    for index, cell in enumerate(cells):
        if not isinstance(cell, dict) or cell.get("cell_type") not in {"markdown", "code"}:
            raise NotebookRejected("Notebook 结果 cell 结构无效。")
        public_cell: dict[str, Any] = {
            "index": index,
            "cell_type": cell["cell_type"],
            "execution_count": cell.get("execution_count") if cell["cell_type"] == "code" else None,
            "outputs": [],
        }
        outputs = cell.get("outputs", []) if cell["cell_type"] == "code" else []
        if not isinstance(outputs, list):
            raise NotebookRejected("Notebook outputs 结构无效。")
        for output in outputs:
            if not isinstance(output, dict):
                raise NotebookRejected("Notebook output 结构无效。")
            output_type = output.get("output_type")
            text_value: str | None = None
            if output_type == "stream":
                text_value = _source_text(output.get("text", ""))
            elif output_type in {"execute_result", "display_data"}:
                data = output.get("data")
                if not isinstance(data, dict):
                    raise NotebookRejected("Notebook display data 结构无效。")
                for mime_type in data:
                    if mime_type != "text/plain":
                        blocked_mime_types.add(str(mime_type)[:128])
                if "text/plain" in data:
                    text_value = _source_text(data["text/plain"])
            elif output_type == "error":
                text_value = "Cell 执行失败；详细堆栈未公开。"
            else:
                raise NotebookRejected("Notebook output 类型无效。")
            if text_value is None:
                continue
            remaining = MAX_PUBLIC_OUTPUT_CHARS - output_chars
            if remaining <= 0:
                break
            safe_text = text_value[: min(8192, remaining)]
            output_chars += len(safe_text)
            public_cell["outputs"].append({"mime_type": "text/plain", "text": safe_text})
        public_cells.append(public_cell)

    return {
        "schema_version": 1,
        "cells": public_cells,
        "blocked_mime_types": sorted(blocked_mime_types),
        "output_truncated": output_chars >= MAX_PUBLIC_OUTPUT_CHARS,
    }
