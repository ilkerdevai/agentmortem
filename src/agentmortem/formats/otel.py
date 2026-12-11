"""OpenTelemetry traces exported as OTLP/JSON.

Supports the two GenAI conventions agents are commonly instrumented with:

* OpenTelemetry GenAI semantic conventions (``gen_ai.*`` attributes), used by the
  OpenAI Agents SDK, OpenLLMetry and others.
* OpenInference (``openinference.span.kind``, ``tool.name``, ``input.value`` …),
  used by Arize Phoenix and its LangChain / LlamaIndex / CrewAI instrumentors.

Each trace becomes one run. Spans are ordered by start time; LLM spans become
assistant steps and tool spans become tool calls plus their results.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from ..models import Run, Step, ToolCall
from .messages import parse_arguments, tools_from_definitions, unwrap_tool_output


def _value(v: Mapping[str, Any]) -> Any:
    for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if key in v:
            return int(v[key]) if key == "intValue" else v[key]
    if "arrayValue" in v:
        return [_value(x) for x in v["arrayValue"].get("values", [])]
    if "kvlistValue" in v:
        return {kv["key"]: _value(kv.get("value", {})) for kv in v["kvlistValue"].get("values", [])}
    return None


def attributes(span: Mapping[str, Any]) -> dict[str, Any]:
    attrs = span.get("attributes") or []
    if isinstance(attrs, Mapping):  # already flattened
        return dict(attrs)
    return {a["key"]: _value(a.get("value", {})) for a in attrs if "key" in a}


def _json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def iter_spans(payload: Any) -> Iterable[dict[str, Any]]:
    """Yield spans from an OTLP/JSON export, a list of exports, or a flat list of spans."""
    if isinstance(payload, list):
        for item in payload:
            yield from iter_spans(item)
        return
    if not isinstance(payload, Mapping):
        return
    if "resourceSpans" in payload:
        for rs in payload["resourceSpans"]:
            for ss in rs.get("scopeSpans") or rs.get("instrumentationLibrarySpans") or []:
                yield from ss.get("spans", [])
    elif "spanId" in payload or "span_id" in payload:
        yield dict(payload)


def is_otlp(payload: Any) -> bool:
    first = payload[0] if isinstance(payload, list) and payload else payload
    return isinstance(first, Mapping) and ("resourceSpans" in first or "spanId" in first)


def _kind(a: Mapping[str, Any]) -> str | None:
    op = a.get("gen_ai.operation.name")
    oi = str(a.get("openinference.span.kind", "")).upper()
    if op == "execute_tool" or oi == "TOOL":
        return "tool"
    if op in ("chat", "text_completion", "generate_content") or oi == "LLM":
        return "llm"
    return None


def _output_message(a: Mapping[str, Any]) -> tuple[str, list[ToolCall], str | None]:
    """Text, tool calls and finish reason of an LLM span's output."""
    text, calls, finish = "", [], None
    out = _json(a.get("gen_ai.output.messages"))
    if isinstance(out, list) and out:
        msg = out[-1]
        finish = msg.get("finish_reason")
        for part in msg.get("parts", []):
            if part.get("type") == "text":
                text += part.get("content", "")
            elif part.get("type") == "tool_call":
                args, raw = parse_arguments(part.get("arguments"))
                calls.append(
                    ToolCall(name=str(part.get("name", "")), arguments=args, raw_arguments=raw, id=part.get("id"))
                )
        return text, calls, finish
    # OpenInference flattened attributes: llm.output_messages.0.message.*
    prefix = "llm.output_messages.0.message."
    text = str(a.get(prefix + "content") or "")
    i = 0
    while f"{prefix}tool_calls.{i}.tool_call.function.name" in a:
        base = f"{prefix}tool_calls.{i}.tool_call."
        args, raw = parse_arguments(a.get(base + "function.arguments"))
        calls.append(
            ToolCall(name=str(a[base + "function.name"]), arguments=args, raw_arguments=raw, id=a.get(base + "id"))
        )
        i += 1
    if not text and not calls and isinstance(a.get("output.value"), str):
        text = a["output.value"]
    return text, calls, a.get("gen_ai.response.finish_reasons") and str(a["gen_ai.response.finish_reasons"])


def _input_task(a: Mapping[str, Any]) -> str:
    msgs = _json(a.get("gen_ai.input.messages"))
    if isinstance(msgs, list):
        for m in msgs:
            if m.get("role") == "user":
                return " ".join(p.get("content", "") for p in m.get("parts", []) if p.get("type") == "text")
    if a.get("llm.input_messages.0.message.role") is not None:
        i = 0
        while f"llm.input_messages.{i}.message.role" in a:
            if a[f"llm.input_messages.{i}.message.role"] == "user":
                return str(a.get(f"llm.input_messages.{i}.message.content", ""))
            i += 1
    return ""


def _hex_id(value: Any) -> str:
    """OTLP/JSON should carry hex IDs, but protobuf JSON encoders emit base64; normalise to hex."""
    text = str(value)
    if len(text) == 24 and text.endswith("=="):
        try:
            raw = base64.b64decode(text, validate=True)
            if len(raw) == 16:
                return raw.hex()
        except (binascii.Error, ValueError):
            pass
    return text


def runs_from_otlp(payload: Any) -> list[Run]:
    traces: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for span in iter_spans(payload):
        trace_id = span.get("traceId") or span.get("trace_id") or "trace"
        traces[_hex_id(trace_id)].append(span)

    runs = []
    for trace_id, spans in traces.items():
        spans.sort(key=lambda s: int(s.get("startTimeUnixNano") or s.get("start_time") or 0))
        steps: list[Step] = []
        tools: dict[str, dict[str, Any]] = {}
        task = ""
        pending: list[ToolCall] = []
        root_output = None

        for span in spans:
            a = attributes(span)
            kind = _kind(a)
            if not task:
                task = _input_task(a)
            if kind == "tool" and a.get("tool.parameters") and (a.get("tool.name") or a.get("gen_ai.tool.name")):
                schema = _json(a["tool.parameters"])
                if isinstance(schema, dict):
                    tools.setdefault(str(a.get("tool.name") or a.get("gen_ai.tool.name")), schema)
            if a.get("gen_ai.tool.definitions"):
                tools.update(tools_from_definitions(_json(a["gen_ai.tool.definitions"])) or {})
            if not span.get("parentSpanId") and kind is None and isinstance(a.get("output.value"), str):
                root_output = a["output.value"]
            failed = (span.get("status") or {}).get("code") in (2, "STATUS_CODE_ERROR", "ERROR")

            if kind == "llm":
                text, calls, finish = _output_message(a)
                pending.extend(calls)
                steps.append(
                    Step(
                        index=len(steps),
                        kind="assistant",
                        content=text,
                        tool_calls=calls,
                        finish_reason=finish,
                        input_tokens=a.get("gen_ai.usage.input_tokens") or a.get("llm.token_count.prompt"),
                        output_tokens=a.get("gen_ai.usage.output_tokens") or a.get("llm.token_count.completion"),
                    )
                )
                if failed:
                    steps[-1].is_error = True
                    steps[-1].content = steps[-1].content or str((span.get("status") or {}).get("message", ""))
            elif kind == "tool":
                name = str(a.get("gen_ai.tool.name") or a.get("tool.name") or span.get("name", "tool"))
                call_id = a.get("gen_ai.tool.call.id")
                raw_args = a.get("gen_ai.tool.call.arguments") or a.get("input.value")
                result = a.get("gen_ai.tool.call.result") or a.get("output.value") or ""
                if failed and not result:
                    result = str((span.get("status") or {}).get("message", "error"))
                match = next((c for c in pending if call_id and c.id == call_id), None) or next(
                    (c for c in pending if c.name == name), None
                )
                if match is not None:
                    pending.remove(match)
                    call_id = call_id or match.id
                else:
                    # The LLM span did not record this call: add it so the run stays complete.
                    args, raw = parse_arguments(raw_args)
                    steps.append(
                        Step(
                            index=len(steps),
                            kind="assistant",
                            tool_calls=[ToolCall(name=name, arguments=args, raw_arguments=raw, id=call_id)],
                        )
                    )
                result, wrapped_error = unwrap_tool_output(str(result))
                failed = failed or bool(wrapped_error)
                steps.append(
                    Step(
                        index=len(steps),
                        kind="tool",
                        content=result,
                        tool_name=name,
                        tool_call_id=call_id,
                        is_error=True if failed else None,
                    )
                )

        if task:
            steps.insert(0, Step(index=0, kind="user", content=task))
        if root_output and not (steps and steps[-1].kind == "assistant" and not steps[-1].tool_calls):
            steps.append(Step(index=len(steps), kind="assistant", content=root_output))
        for i, s in enumerate(steps):
            s.index = i
        runs.append(Run(id=trace_id, steps=steps, tools=tools or None))
    return runs
