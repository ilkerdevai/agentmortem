"""Core data types: a run is the ordered list of steps an agent took for one task."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

StepKind = Literal["system", "user", "assistant", "tool"]


@dataclass
class ToolCall:
    """A tool invocation requested by the model."""

    name: str
    arguments: Any = None
    """Parsed arguments (usually a dict). ``None`` when the raw string was not valid JSON."""
    raw_arguments: str | None = None
    id: str | None = None

    @property
    def arguments_valid_json(self) -> bool:
        return self.raw_arguments is None or self.arguments is not None

    def signature(self) -> str:
        """Stable key for "the same call": name plus canonical arguments."""
        if self.arguments is not None:
            args = json.dumps(self.arguments, sort_keys=True, ensure_ascii=False)
        else:
            args = (self.raw_arguments or "").strip()
        return f"{self.name}({args})"


@dataclass
class Step:
    """One message or tool result in the run, in order."""

    index: int
    kind: StepKind
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_name: str | None = None
    """For tool steps: which tool produced this result."""
    tool_call_id: str | None = None
    is_error: bool | None = None
    """Explicit error flag from the trace. ``None`` means unknown; heuristics decide."""
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None


@dataclass
class Run:
    """Everything an agent did for one task."""

    id: str
    steps: list[Step]
    tools: dict[str, dict[str, Any]] | None = None
    """Tool name -> JSON schema of its parameters, when known."""
    success: bool | None = None
    """Ground-truth outcome label, when known."""
    expected_output: str | None = None
    max_steps: int | None = None
    context_window: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def task(self) -> str:
        return next((s.content for s in self.steps if s.kind == "user" and s.content.strip()), "")

    @property
    def final_answer(self) -> str | None:
        """The last assistant message, if it is not just a tool request."""
        for step in reversed(self.steps):
            if step.kind == "assistant":
                return step.content if not step.tool_calls else None
            if step.kind == "tool":
                return None
        return None

    @property
    def tool_calls(self) -> list[tuple[Step, ToolCall]]:
        return [(s, c) for s in self.steps if s.kind == "assistant" for c in s.tool_calls]

    @property
    def tool_results(self) -> list[Step]:
        return [s for s in self.steps if s.kind == "tool"]
