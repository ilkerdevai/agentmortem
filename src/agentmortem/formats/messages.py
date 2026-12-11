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


_LANGCHAIN_ROLES = {
    "human": "user",
    "ai": "assistant",
    "AIMessageChunk": "assistant",
    "tool": "tool",
    "system": "system",
    "function": "tool",
    "chat": "user",
}


def unwrap_tool_output(text: str) -> tuple[str, bool | None]:
    """Unwrap a serialized LangChain ToolMessage ({"type": "tool", "data": {...}}) into (content, is_error)."""
    if not text or not text.lstrip().startswith("{"):
        return text, None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text, None
    if isinstance(data, Mapping) and data.get("type") == "tool" and isinstance(data.get("data"), Mapping):
        inner = data["data"]
        status = inner.get("status")
        return _text(inner.get("content")), (status == "error") if status else None
    return text, None


def _from_langchain(msg: Mapping[str, Any]) -> dict[str, Any]:
    """LangChain message dict (model_dump or messages_to_dict) -> OpenAI-style message."""
    if "data" in msg and isinstance(msg["data"], Mapping):
        msg = {**msg["data"], "type": msg.get("type", msg["data"].get("type"))}
    role = _LANGCHAIN_ROLES.get(str(msg.get("type")), "user")
    out: dict[str, Any] = {"role": role, "content": msg.get("content")}
    if role == "assistant":
        calls = [
            {"id": tc.get("id"), "function": {"name": tc.get("name"), "arguments": tc.get("args")}}
            for tc in msg.get("tool_calls") or []
        ]
        calls += [
            {"id": tc.get("id"), "function": {"name": tc.get("name"), "arguments": tc.get("args") or ""}}
            for tc in msg.get("invalid_tool_calls") or []
        ]
        if calls:
            out["tool_calls"] = calls
        usage = msg.get("usage_metadata") or {}
        if usage:
            out["usage"] = usage
        meta = msg.get("response_metadata") or {}
        if meta.get("finish_reason") or meta.get("stop_reason"):
            out["finish_reason"] = meta.get("finish_reason") or meta.get("stop_reason")
    elif role == "tool":
        out["tool_call_id"] = msg.get("tool_call_id")
        out["name"] = msg.get("name")
        if msg.get("status") == "error":
            out["is_error"] = True
    return out


def normalize_messages(messages: Sequence[Any]) -> list[dict[str, Any]]:
    """Bring LangChain messages and OpenAI Responses / Agents SDK items into one chat shape."""
    out: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, Mapping):
            raise FormatError(f"message is not an object: {msg!r:.80}")
        kind = msg.get("type")
        if kind in _LANGCHAIN_ROLES and ("role" not in msg or "data" in msg):
            out.append(_from_langchain(msg))
        elif kind in ("function_call", "mcp_call", "custom_tool_call"):  # OpenAI Responses API
            call = {
                "id": msg.get("call_id") or msg.get("id"),
                "function": {"name": msg.get("name"), "arguments": msg.get("arguments", msg.get("input"))},
            }
            last = out[-1] if out else None
            if last and last.get("role") == "assistant" and last.get("_responses"):
                last["tool_calls"].append(call)
            else:
                out.append({"role": "assistant", "content": "", "tool_calls": [call], "_responses": True})
            if kind == "mcp_call" and ("output" in msg or "error" in msg):
                out.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "name": msg.get("name"),
                        "content": msg.get("error") or msg.get("output") or "",
                        "is_error": bool(msg.get("error")),
                    }
                )
        elif kind in ("function_call_output", "custom_tool_call_output"):
            out.append({"role": "tool", "tool_call_id": msg.get("call_id"), "content": msg.get("output")})
        elif kind in ("reasoning", "web_search_call", "file_search_call", "computer_call", "image_generation_call"):
            continue
        elif kind == "message" or "role" in msg:
            item = dict(msg)
            if item.get("role") == "assistant" and out and out[-1].get("_responses") and not item.get("tool_calls"):
                out[-1].pop("_responses", None)
            out.append(item)
        else:
            raise FormatError(f"unknown message role: {msg.get('role')!r} (type {kind!r})")
    for item in out:
        item.pop("_responses", None)
    return out


def steps_from_messages(messages: Sequence[Mapping[str, Any]]) -> list[Step]:
    steps: list[Step] = []
    names_by_id: dict[str, str] = {}
    messages = normalize_messages(messages)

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
            if isinstance(content, list) and all(isinstance(b, Mapping) for b in content):
                content = [b for b in content if b.get("type") != "tool_use"] + [
                    b for b in content if b.get("type") == "tool_use"
                ]
            for tc in msg.get("tool_calls") or []:  # OpenAI
                fn = tc.get("function", tc)
                args, raw = parse_arguments(fn.get("arguments", fn.get("args")))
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
            text, wrapped_error = unwrap_tool_output(_text(content))
            add(
                kind="tool",
                content=text,
                tool_call_id=call_id,
                tool_name=msg.get("name") or names_by_id.get(call_id or ""),
                is_error=msg.get("is_error") if msg.get("is_error") is not None else wrapped_error,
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
    key = next((k for k in ("messages", "transcript", "conversation") if k in record), None)
    messages = record.get(key) if key else None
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
