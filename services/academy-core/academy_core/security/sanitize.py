from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse


ALLOWED_TAGS = {
    "a", "blockquote", "br", "code", "div", "em", "h1", "h2", "h3", "h4",
    "li", "ol", "p", "pre", "span", "strong", "table", "tbody", "td", "th",
    "thead", "tr", "ul",
}
ALLOWED_ATTRIBUTES = {"a": {"href", "title"}}
DROP_CONTENT_TAGS = {"script", "style", "iframe", "object", "embed", "svg", "foreignObject"}
EVENT_ATTRIBUTE = re.compile(r"^on[a-z]+$", re.IGNORECASE)


@dataclass(frozen=True)
class SanitizationResult:
    value: str
    removed: tuple[str, ...]
    blocked: bool = False


class _SafeHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.removed: list[str] = []
        self._drop_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in DROP_CONTENT_TAGS:
            self.removed.append(tag)
            self._drop_depth += 1
            return
        if self._drop_depth:
            return
        if tag not in ALLOWED_TAGS:
            self.removed.append(tag)
            return
        safe_attrs: list[str] = []
        allowed = ALLOWED_ATTRIBUTES.get(tag, set())
        for key, value in attrs:
            key = key.lower()
            if EVENT_ATTRIBUTE.match(key) or key not in allowed:
                if key.startswith("on") or key in {"style", "srcdoc", "formaction"}:
                    self.removed.append(f"attr:{key}")
                continue
            if value is None:
                continue
            if key == "href":
                parsed = urlparse(value)
                if parsed.scheme not in {"", "http", "https"}:
                    self.removed.append("href")
                    continue
            escaped = value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
            safe_attrs.append(f' {key}="{escaped}"')
        self.parts.append(f"<{tag}{''.join(safe_attrs)}>")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in DROP_CONTENT_TAGS and self._drop_depth:
            self._drop_depth -= 1
            return
        if self._drop_depth or tag not in ALLOWED_TAGS:
            return
        self.parts.append(f"</{tag}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_data(self, data: str) -> None:
        if not self._drop_depth:
            self.parts.append(escape(data, quote=False))


def sanitize_html(value: str) -> SanitizationResult:
    parser = _SafeHTMLParser()
    parser.feed(value)
    parser.close()
    return SanitizationResult("".join(parser.parts), tuple(parser.removed), bool(parser.removed))


def sanitize_svg(value: str) -> SanitizationResult:
    lowered = value.lower()
    dangerous = any(
        marker in lowered
        for marker in ("<script", "foreignobject", "javascript:", " onload", " onclick", "<iframe")
    )
    if dangerous:
        return SanitizationResult("", ("svg-dangerous-content",), True)
    # M0 uses a deny-by-default renderer until a reviewed SVG allowlist exists.
    return SanitizationResult("", ("svg-rendering-disabled",), True)


def sanitize_mermaid(value: str) -> SanitizationResult:
    lowered = value.lower()
    active_lines = ("\n" + lowered).splitlines()
    if (
        re.search(r"<\s*/?\s*[a-z][^>]*>", lowered) is not None
        or "javascript:" in lowered
        or any(line.lstrip().startswith(("click ", "linkstyle ", "%%{")) for line in active_lines)
    ):
        return SanitizationResult("", ("mermaid-markup",), True)
    return SanitizationResult(value.strip(), ())


def sanitize_notebook(value: str | dict[str, Any]) -> SanitizationResult:
    try:
        notebook = json.loads(value) if isinstance(value, str) else copy.deepcopy(value)
    except json.JSONDecodeError:
        return SanitizationResult("", ("invalid-json",), True)
    if not isinstance(notebook, dict) or not isinstance(notebook.get("cells"), list):
        return SanitizationResult("", ("invalid-notebook",), True)
    removed: list[str] = []
    for cell in notebook["cells"]:
        if not isinstance(cell, dict):
            removed.append("invalid-cell")
            continue
        outputs = cell.get("outputs", [])
        if not isinstance(outputs, list):
            cell["outputs"] = []
            removed.append("invalid-outputs")
            continue
        clean_outputs = []
        for output in outputs:
            if not isinstance(output, dict):
                removed.append("invalid-output")
                continue
            clean = {key: output[key] for key in ("output_type", "name", "metadata", "execution_count") if key in output}
            data = output.get("data")
            if isinstance(data, dict):
                clean_data: dict[str, Any] = {}
                for mime, payload in data.items():
                    if mime in {"text/plain", "image/png", "image/jpeg"}:
                        clean_data[mime] = payload
                    elif mime in {"text/markdown", "text/html", "application/javascript"}:
                        if mime == "text/markdown":
                            clean_data[mime] = sanitize_html(str(payload)).value
                        else:
                            removed.append(f"notebook:{mime}")
                    else:
                        removed.append(f"notebook:{mime}")
                if clean_data:
                    clean["data"] = clean_data
            if "text" in output:
                clean["text"] = output["text"]
            clean_outputs.append(clean)
        cell["outputs"] = clean_outputs
    return SanitizationResult(json.dumps(notebook, ensure_ascii=False), tuple(removed), bool(removed))
