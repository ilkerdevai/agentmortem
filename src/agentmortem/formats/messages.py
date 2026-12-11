"""Chat-message transcripts: OpenAI (Chat Completions) and Anthropic (Messages) shapes.

Most agent frameworks can export a run as the list of messages they sent to the
model, so this is the most portable input format.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from ..models import Run, Step, ToolCall


class FormatError(ValueError):
    """Raised when a record cannot be read as an agent run."""


def parse_arguments(raw: Any) -> tuple[Any, str | None]:
    """Return (parsed arguments, raw string). Parsed is None when the string is not JSON."""
    if raw is None:
        return {}, None
    if isinstance(raw, str):
        try:
            return json.loads(raw) if raw.strip() else {}, raw
        except json.JSONDecodeError:
            return None, raw
    return raw, None


def _text(content: Any) -> str:
    """Flatten message content (string or list of blocks) to text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, Mapping):
        return str(content.get("text") or content.get("content") or "")
    if isinstance(content, Sequence):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, Mapping) and block.get("type") in (None, "text", "output_text", "input_text"):
                parts.append(str(block.get("text", "")))
        return "\n".join(p for p in parts if p)
    return str(content)


def tools_from_definitions(defs: Any) -> dict[str, dict[str, Any]] | None:
    """Accept OpenAI tool definitions, Anthropic tool definitions, or a {name: schema} mapping."""
    if not defs:
        return None
    if isinstance(defs, Mapping):
        return {str(k): (dict(v) if isinstance(v, Mapping) else {}) for k, v in defs.items()}
    tools: dict[str, dict[str, Any]] = {}
    for d in defs:
        if not isinstance(d, Mapping):
            continue
        fn: Mapping[str, Any] = d["function"] if isinstance(d.get("function"), Mapping) else d
        name = fn.get("name")
        if not name:
            continue
        schema = fn.get("parameters") or fn.get("input_schema") or fn.get("inputSchema") or {}
        tools[str(name)] = dict(schema) if isinstance(schema, Mapping) else {}
    return tools or None


def steps_from_messages(messages: Sequence[Mapping[str, Any]]) -> list[Step]:
    steps: list[Step] = []
    names_by_id: dict[str, str] = {}

    def add(**kw: Any) -> None:
        steps.append(Step(index=len(steps), **kw))

    for msg in messages:
        if not isinstance(msg, Mapping):
            raise FormatError(f"message is not an object: {msg!r:.80}")
        role = msg.get("role")
        content = msg.get("content")

        if role in ("system", "developer"):
            add(kind="system", content=_text(content))
            continue

        if role == "assistant":
            calls: list[ToolCall] = []
            for tc in msg.get("tool_calls") or []:  # OpenAI
                fn = tc.get("function", tc)
                args, raw = parse_arguments(fn.get("arguments"))
                call = ToolCall(name=str(fn.get("name", "")), arguments=args, raw_arguments=raw, id=tc.get("id"))
                calls.append(call)
            if isinstance(content, list):  # Anthropic tool_use blocks
                for block in content:
                    if isinstance(block, Mapping) and block.get("type") == "tool_use":
                        args, raw = parse_arguments(block.get("input"))
                        calls.append(
                            ToolCall(
                                name=str(block.get("name", "")), arguments=args, raw_arguments=raw, id=block.get("id")
                            )
                        )
            for c in calls:
                if c.id:
                    names_by_id[c.id] = c.name
            usage = msg.get("usage") or {}
            add(
                kind="assistant",
                content=_text(content),
                tool_calls=calls,
                finish_reason=msg.get("finish_reason") or msg.get("stop_reason"),
                input_tokens=usage.get("input_tokens") or usage.get("prompt_tokens"),
                output_tokens=usage.get("output_tokens") or usage.get("completion_tokens"),
            )
            continue

        if role in ("tool", "function"):  # OpenAI tool result
            call_id = msg.get("tool_call_id")
            add(
                kind="tool",
                content=_text(content),
                tool_call_id=call_id,
                tool_name=msg.get("name") or names_by_id.get(call_id or ""),
                is_error=msg.get("is_error"),
            )
            continue

        if role == "user":
            if isinstance(content, list) and any(
                isinstance(b, Mapping) and b.get("type") == "tool_result" for b in content
            ):  # Anthropic tool results ride in a user turn
                for block in content:
                    if isinstance(block, Mapping) and block.get("type") == "tool_result":
                        call_id = block.get("tool_use_id")
                        add(
                            kind="tool",
                            content=_text(block.get("content")),
                            tool_call_id=call_id,
                            tool_name=names_by_id.get(call_id or ""),
                            is_error=block.get("is_error"),
                        )
                text = _text([b for b in content if isinstance(b, Mapping) and b.get("type") == "text"])
                if text:
                    add(kind="user", content=text)
            else:
                add(kind="user", content=_text(content))
            continue

        raise FormatError(f"unknown message role: {role!r}")
    return steps


def run_from_record(record: Mapping[str, Any], index: int = 0) -> Run:
    """Build a Run from {"messages": [...], "tools": [...], "success": bool, ...}."""
    messages = record.get("messages") or record.get("transcript") or record.get("conversation")
    if not isinstance(messages, list):
        raise FormatError(f"run {index + 1}: no 'messages' list")
    success = record.get("success", record.get("outcome", record.get("correct")))
    if isinstance(success, str):
        success = success.lower() in {"success", "pass", "passed", "true", "ok", "resolved"}
    return Run(
        id=str(record.get("id") or record.get("run_id") or f"run-{index + 1:02d}"),
        steps=steps_from_messages(messages),
        tools=tools_from_definitions(record.get("tools")),
        success=None if success is None else bool(success),
        expected_output=record.get("expected_output") or record.get("expected") or record.get("reference"),
        max_steps=record.get("max_steps") or record.get("max_iterations"),
        context_window=record.get("context_window"),
        metadata={k: v for k, v in record.items() if k in ("model", "agent", "tags", "metadata")},
    )
