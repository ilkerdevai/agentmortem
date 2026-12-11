"""Save agent runs as you execute them, ready for ``agentmortem run``."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any


class RunRecorder:
    """Append one JSON line per agent run.

    >>> rec = RunRecorder("runs.jsonl")
    >>> rec.record(messages=messages, tools=tools, success=passed, id="ticket-123")

    ``messages`` is the OpenAI- or Anthropic-style message list your agent produced.
    Pydantic models (e.g. SDK message objects) are converted with ``model_dump()``.
    """

    def __init__(self, path: str | Path, append: bool = True) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not append:
            self.path.write_text("", encoding="utf-8")

    def record(
        self,
        messages: Sequence[Any],
        tools: Sequence[Any] | None = None,
        success: bool | None = None,
        expected_output: str | None = None,
        id: str | None = None,
        **metadata: Any,
    ) -> None:
        row = {
            "id": id,
            "messages": [_plain(m) for m in messages],
            "tools": [_plain(t) for t in tools] if tools else None,
            "success": success,
            "expected_output": expected_output,
            **metadata,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({k: v for k, v in row.items() if v is not None}, ensure_ascii=False, default=str) + "\n")


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(exclude_none=True)
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return obj
