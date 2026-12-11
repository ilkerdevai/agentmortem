# Input formats

## 1. Chat transcripts (one run per JSON line)

```json
{"id": "ticket-123",
 "success": false,
 "expected_output": "optional reference answer",
 "messages": [
   {"role": "system", "content": "You are a support agent."},
   {"role": "user", "content": "Refund order A-1042"},
   {"role": "assistant", "content": null, "tool_calls": [
     {"id": "c1", "type": "function", "function": {"name": "issue_refund", "arguments": "{\"order_id\": \"A-1042\"}"}}]},
   {"role": "tool", "tool_call_id": "c1", "content": "{\"error\": \"amount is required\"}"},
   {"role": "assistant", "content": "Your refund is on its way!"}
 ],
 "tools": [{"type": "function", "function": {"name": "issue_refund", "parameters": {"type": "object"}}}]}
```

Anthropic Messages format (`tool_use` / `tool_result` blocks) works the same way. Optional fields:
`success` (also `outcome`, `correct`), `expected_output`, `max_steps`, `context_window`, `model`.
A file holding only a list of messages is read as one run.

LangChain / LangGraph message dicts (`type: "human" | "ai" | "tool"`, including
`ToolMessage(status="error")` and `invalid_tool_calls`) and OpenAI Agents SDK / Responses API items
(`result.to_input_list()`: `function_call`, `function_call_output`, `mcp_call`) are accepted in place
of chat messages.

## 2. OpenTelemetry (OTLP/JSON)

Spans following the OpenTelemetry GenAI semantic conventions (`gen_ai.operation.name`,
`gen_ai.tool.name`, `gen_ai.output.messages`, …) or OpenInference (`openinference.span.kind`,
`tool.name`, `llm.output_messages.*`, …). Each trace ID becomes one run, ordered by start time. Span
status `ERROR` marks a failed step.

## 3. Tool definitions

`--tools` accepts OpenAI (`{"type": "function", "function": {...}}`), Anthropic
(`{"name", "input_schema"}`), MCP (`{"name", "inputSchema"}`) or a `{name: schema}` mapping.

## Recording from Python

```python
from agentmortem import RunRecorder

rec = RunRecorder("runs.jsonl")
result = agent.run(task)  # your agent
rec.record(messages=result.messages, tools=TOOLS, success=grade(result), id=task.id)
```
