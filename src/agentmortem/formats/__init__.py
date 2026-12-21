"""Readers for agent traces. ``load_runs`` detects the format automatically."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..models import Run
from .messages import FormatError, run_from_record, tools_from_definitions
from .otel import is_otlp, runs_from_otlp

__all__ = ["FormatError", "load_runs", "load_tools", "runs_from_data"]


def _read(path: Path) -> Any:
    if str(path) == "-":  # `agentmortem run -` reads standard input
        path = Path("<stdin>")
        raw = sys.stdin.buffer.read().decode("utf-8-sig")
    else:
        if not path.exists():
            raise FormatError(f"file not found: {path}")
        raw = path.read_text(encoding="utf-8-sig")  # tolerate a BOM (Windows tools add one)
    stripped = raw.lstrip()
    if path.suffix in (".jsonl", ".ndjson") or (stripped[:1] == "{" and "\n{" in raw.strip()):
        rows = []
        for n, line in enumerate(raw.splitlines(), 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise FormatError(f"{path}:{n}: invalid JSON ({exc.msg})") from None
        return rows
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise FormatError(f"{path}: invalid JSON ({exc.msg})") from None


def runs_from_data(data: Any) -> list[Run]:
    """Turn parsed JSON (run records, a single run, or an OTLP export) into runs."""
    if is_otlp(data):
        return runs_from_otlp(data)
    if isinstance(data, Mapping):
        if "runs" in data:
            data = data["runs"]
        elif "messages" in data:
            data = [data]
        else:
            raise FormatError("expected a list of runs, a run with 'messages', or an OTLP/JSON export")
    if not isinstance(data, list):
        raise FormatError("expected a list of runs")
    if data and isinstance(data[0], Mapping) and "role" in data[0]:
        data = [{"messages": data}]  # a bare message list is one run
    return [run_from_record(r, i) for i, r in enumerate(data)]


def load_runs(path: str | Path, tools: dict[str, dict[str, Any]] | None = None) -> list[Run]:
    runs = runs_from_data(_read(Path(path)))
    if tools:
        for run in runs:
            run.tools = {**tools, **(run.tools or {})}
    return runs


def load_tools(path: str | Path) -> dict[str, dict[str, Any]]:
    """Tool definitions (OpenAI, Anthropic or MCP style, or {name: schema})."""
    data = _read(Path(path))
    if isinstance(data, Mapping) and "tools" in data:
        data = data["tools"]
    tools = tools_from_definitions(data)
    if not tools:
        raise FormatError(f"{path}: no tool definitions found")
    return tools
