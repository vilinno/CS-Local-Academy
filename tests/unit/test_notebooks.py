from __future__ import annotations

import json

import pytest

from academy_core.notebooks import (
    STARTER_NOTEBOOK,
    NotebookRejected,
    normalize_notebook_source,
    sanitize_executed_notebook,
)


def test_normalize_notebook_clears_old_outputs_and_metadata():
    notebook = json.loads(json.dumps(STARTER_NOTEBOOK))
    code = notebook["cells"][1]
    code["execution_count"] = 99
    code["metadata"] = {"trusted": True}
    code["outputs"] = [
        {
            "output_type": "display_data",
            "data": {"text/html": "<script>alert(1)</script>"},
            "metadata": {},
        }
    ]

    normalized = json.loads(
        normalize_notebook_source(json.dumps(notebook).encode("utf-8"))
    )

    assert normalized["cells"][1]["execution_count"] is None
    assert normalized["cells"][1]["outputs"] == []
    assert normalized["cells"][1]["metadata"] == {}
    assert "<script>" not in json.dumps(normalized)


def test_normalize_notebook_rejects_raw_and_unknown_cells():
    notebook = json.loads(json.dumps(STARTER_NOTEBOOK))
    notebook["cells"].append(
        {"cell_type": "raw", "metadata": {}, "source": "unsafe"}
    )
    with pytest.raises(NotebookRejected):
        normalize_notebook_source(json.dumps(notebook).encode("utf-8"))


def test_sanitize_executed_notebook_keeps_text_and_blocks_active_mime():
    notebook = json.loads(json.dumps(STARTER_NOTEBOOK))
    notebook["cells"][1]["execution_count"] = 1
    notebook["cells"][1]["outputs"] = [
        {
            "output_type": "display_data",
            "data": {
                "text/plain": "[1, 4, 9, 16]",
                "text/html": "<script>alert(1)</script>",
                "application/javascript": "alert(2)",
                "image/svg+xml": "<svg onload='alert(3)'/>",
                "application/vnd.jupyter.widget-view+json": {"model_id": "secret"},
            },
            "metadata": {},
        }
    ]

    public = sanitize_executed_notebook(json.dumps(notebook).encode("utf-8"))

    assert public["cells"][1]["outputs"] == [
        {"mime_type": "text/plain", "text": "[1, 4, 9, 16]"}
    ]
    assert public["blocked_mime_types"] == [
        "application/javascript",
        "application/vnd.jupyter.widget-view+json",
        "image/svg+xml",
        "text/html",
    ]
    serialized = json.dumps(public)
    assert "alert(" not in serialized
    assert "model_id" not in serialized
