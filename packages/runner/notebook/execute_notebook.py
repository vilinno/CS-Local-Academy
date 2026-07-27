from __future__ import annotations

import json
from pathlib import Path

import nbformat
from nbclient import NotebookClient


WORKSPACE = Path("/workspace")
SOURCE = WORKSPACE / "analysis.ipynb"
EXECUTED = WORKSPACE / "executed.ipynb"
RESULT = WORKSPACE / "result.json"


def write_result(*, passed: bool, message: str) -> None:
    payload = {
        "score": 1 if passed else 0,
        "max_score": 1,
        "summary": "Notebook 已从头执行。" if passed else "Notebook 执行失败。",
        "cases": [
            {
                "public_id": "notebook-execution",
                "visibility": "public",
                "status": "passed" if passed else "failed",
                "points": 1 if passed else 0,
                "max_points": 1,
                "message": message,
            }
        ],
    }
    RESULT.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def main() -> None:
    try:
        notebook = nbformat.read(SOURCE, as_version=4)
        for cell in notebook.cells:
            if cell.cell_type == "code":
                cell.outputs = []
                cell.execution_count = None
        client = NotebookClient(
            notebook,
            timeout=5,
            kernel_name="python3",
            allow_errors=False,
            resources={"metadata": {"path": str(WORKSPACE)}},
        )
        client.execute()
        nbformat.write(notebook, EXECUTED)
        write_result(passed=True, message="全部 cell 已使用全新 kernel 从第一格执行。")
    except Exception:
        EXECUTED.unlink(missing_ok=True)
        write_result(passed=False, message="Notebook 未能完成；请检查 cell 顺序与代码。")


if __name__ == "__main__":
    main()
