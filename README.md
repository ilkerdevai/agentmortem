<h1 align="center">agentmortem</h1>

<p align="center">
  <b>Find out <i>why</i> your AI agent failed.</b><br/>
  Post-mortems for agent runs: every failure traced to its root cause in tool calls, loops, context or the final answer, with the fix.
</p>

<p align="center">
  <a href="https://github.com/ilkerdevai/agentmortem/actions/workflows/ci.yml"><img src="https://github.com/ilkerdevai/agentmortem/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/agentmortem/"><img src="https://img.shields.io/pypi/v/agentmortem?color=ef4444" alt="PyPI"></a>
  <a href="https://github.com/marketplace/actions/agentmortem"><img src="https://img.shields.io/badge/GitHub%20Marketplace-agentmortem-2088FF?logo=githubactions&logoColor=white" alt="GitHub Marketplace"></a>
  <a href="https://pypi.org/project/agentmortem/"><img src="https://img.shields.io/pypi/pyversions/agentmortem" alt="Python versions"></a>
  <a href="https://github.com/ilkerdevai/agentmortem/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license"></a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/ilkerdevai/agentmortem/main/docs/demo.svg" alt="agentmortem report: failures by stage, a prioritised fix list and per-run explanations" width="860">
</p>

---

Your agent passes 14% of its test scenarios. Tracing tools show you **what** happened: 40 spans, 19 tool calls, a wall of JSON. They don't tell you **why** it failed or what to change.

**agentmortem reads the runs and writes the post-mortem.** Each failed run gets one root cause, with the steps that prove it:

> *"Step 2 calls `issue_refund` with invalid arguments: missing required `order_id`; unknown argument `order`; `amount` should be number, got str."* → tighten the schema, add an example call
>
> *"`update_address` failed at step 5 and was never retried successfully, but the final answer does not mention it."* → the agent told the customer it worked

- **Root causes, not dashboards.** Thirteen failure types across five stages, ordered so upstream causes explain downstream symptoms (a loop explains the step limit it hits).
- **Works with what you already have.** OpenAI, Anthropic and LangChain messages, OpenAI Agents SDK / Responses API items, and OpenTelemetry traces (GenAI semantic conventions and OpenInference). [Tested against real LangGraph and OpenAI Agents SDK output.](https://github.com/ilkerdevai/agentmortem/tree/main/scripts/capture)
- **Checks tool calls against your schemas.** Invented tools, missing, unknown, mistyped and malformed arguments, with the closest valid tool name.
- **Offline and deterministic.** No API key, no LLM calls, no data leaves your machine.
- **Use it anywhere.** CLI, Python API, HTTP API, Docker, GitHub Action, MCP server and a Claude skill.

## Try it in 10 seconds

```bash
pip install agentmortem
agentmortem demo
```

The demo is a customer-support agent with one failure of every kind. Add `--show all` to see every run, or open the [example HTML report](https://ilkerdevai.github.io/agentmortem/example-report.html), which shows each run step by step.

## What it finds

| Stage | Failure | What it means |
|---|---|---|
| **Infrastructure** | Infrastructure error | A 429, 5xx or timeout broke the run and was never recovered. Not the agent's fault, but it still failed. |
| **Context** | Context window overflow | The conversation outgrew the window, or the answer was cut off (`finish_reason: length`). |
| **Tool calls** | Called a tool that does not exist | The model invented a tool name. agentmortem suggests the one it probably meant. |
| **Tool calls** | Invalid tool arguments | Missing, unknown, mistyped, out-of-range or non-JSON arguments, checked against your tool schemas. |
| **Tool calls** | Tool failed and the agent could not recover | A call failed, nothing fixed it, and the run ended without completing the task. |
| **Control flow** | Retried a failing call unchanged | The same call with the same arguments failed again and again. |
| **Control flow** | Stuck in a loop | The same call, or a repeating sequence like `search → open → search → open`, with no progress. |
| **Control flow** | Ran out of steps | The run hit its iteration or recursion limit without an answer. |
| **Answer** | Ignored a tool error | A call failed, was never fixed, and the agent answered as if it had worked. |
| **Answer** | Claimed an action it never took | "I've sent the invoice", with no tool call that sends anything. |
| **Answer** | Answer not supported by tool results | The final answer states figures no tool returned. |
| **Answer** | Gave up without trying | The agent declined without calling any of its tools. |
| **Answer** | Wrong answer despite a clean run | Nothing broke, but the answer does not match the expected output. |

Run `agentmortem causes` for the full list with fixes.

## How it works

1. **Normalise.** Every input format becomes the same ordered list of steps: user, assistant (with tool calls), tool results.
2. **Detect.** Independent detectors look for each failure pattern and record the step numbers that prove it: schema validation for arguments, signature matching for retries and loops (including multi-step cycles), error classification for tool results, claim and acknowledgement patterns for answers, and number grounding against tool outputs.
3. **Decide.** If the run's outcome is known (a `success` label or an `expected_output`), that decides pass or fail. Otherwise a run fails when a problem is detected. The root cause is the most upstream finding; the rest are listed as consequences.
4. **Prioritise.** The report groups runs by root cause and orders the fixes by how many runs they affect.

## Quickstart with your agent

**Record runs** as your agent executes them. Pass the agent's own message list: OpenAI or Anthropic dicts, LangChain / LangGraph message objects, or OpenAI Agents SDK `result.to_input_list()` all work as they are:

```python
from agentmortem import RunRecorder

recorder = RunRecorder("runs.jsonl")
for scenario in test_scenarios:
    messages = my_agent.run(scenario.task)  # the agent's full message list
    recorder.record(
        messages=messages,
        tools=TOOLS,  # optional: enables argument checks
        success=scenario.check(messages),  # optional: ground-truth outcome
        id=scenario.id,
    )
```

**Then run the post-mortem:**

```bash
agentmortem run runs.jsonl
```

Already tracing with OpenTelemetry? Export the spans as OTLP/JSON and point agentmortem at the file: `agentmortem run traces.json --tools tools.json`. Each trace becomes one run.

## Ways to use it

### CLI

```bash
agentmortem run runs.jsonl --tools tools.json              # terminal report
agentmortem run runs.jsonl -f markdown                     # for PRs and issues
agentmortem run runs.jsonl -f json -o report.json          # every finding with step numbers
agentmortem run runs.jsonl --fail-under 0.9                # exit 1 below 90%: CI gate
agentmortem run runs.jsonl --save-html report.html --save-json report.json
cat runs.jsonl | agentmortem run -                         # read from stdin
```

### Python API

```python
from agentmortem import analyze, load_runs, load_tools

report = analyze(load_runs("runs.jsonl", tools=load_tools("tools.json")))

print(f"{report.success_rate:.0%} of runs succeeded, {report.wasted_calls} tool calls wasted")
print(report.by_stage())  # {'Tool calls': 14, 'Answer': 9, ...}
for item in report.fix_plan():
    print(item.cause.title, item.count, item.cause.fixes[0])
for d in report.failures:
    print(d.run.id, d.cause.code, d.explanation)
```

### HTTP API and Docker

```bash
pip install "agentmortem[server]"
agentmortem serve --port 8000            # interactive docs at http://localhost:8000/docs
docker build -t agentmortem . && docker run -p 8000:8000 agentmortem
```

```bash
curl -s localhost:8000/v1/analyze -H 'content-type: application/json' -d '{
  "runs": [{"id": "r1", "messages": [
    {"role": "user", "content": "Email me my invoice."},
    {"role": "assistant", "content": "I have sent the invoice to your email."}]}]
}'
```

Endpoints: `POST /v1/analyze` (JSON), `POST /v1/analyze/markdown`, `POST /v1/analyze/html`, `GET /v1/causes`, `GET /health`. The body also accepts an OTLP/JSON export as `runs`.

### GitHub Action

Gate merges on your agent's scenario suite, with the post-mortem in the job summary:

```yaml
- run: python run_agent_scenarios.py      # writes runs.jsonl
- uses: ilkerdevai/agentmortem@v0
  with:
    traces: runs.jsonl
    tools: tools.json
    fail-under: "0.9"
- uses: actions/upload-artifact@v4
  if: always()
  with:
    name: agentmortem-report
    path: agentmortem-report.html
```

Outputs: `success-rate`, `failed`, `json-report`.

### MCP server: let your coding agent read the post-mortem

```bash
pip install "agentmortem[mcp]"
claude mcp add --transport stdio agentmortem -- agentmortem mcp    # Claude Code
```

For Claude Desktop, Cursor and other MCP clients: `{ "mcpServers": { "agentmortem": { "command": "agentmortem", "args": ["mcp"] } } }`.

Tools: `analyze_file`, `analyze_runs`, `input_format`, `list_failure_types`. Then ask: *"Why did my agent fail these runs, and how do I fix it?"*

### Claude skill and Claude Code plugin

The [`diagnose-agent`](https://github.com/ilkerdevai/agentmortem/tree/main/skills/diagnose-agent) skill teaches Claude the whole workflow: collect runs, analyse them, confirm the diagnosis on the cited steps, and change the agent's tool schemas, error messages, loop guards or prompts.

```bash
/plugin marketplace add ilkerdevai/agentmortem
/plugin install agentmortem@agentmortem
```

For Claude.ai, download `diagnose-agent-skill.zip` from the [latest release](https://github.com/ilkerdevai/agentmortem/releases) and upload it under *Customize → Skills*.

## Input formats

<details>
<summary><b>Chat transcripts</b> (OpenAI or Anthropic), one run per JSON line</summary>

```json
{"id": "ticket-123", "success": false,
 "messages": [
   {"role": "user", "content": "Refund order A-1042"},
   {"role": "assistant", "content": null, "tool_calls": [{"id": "c1", "type": "function",
     "function": {"name": "issue_refund", "arguments": "{\"order_id\": \"A-1042\"}"}}]},
   {"role": "tool", "tool_call_id": "c1", "content": "{\"error\": \"amount is required\"}"},
   {"role": "assistant", "content": "Your refund is on its way!"}],
 "tools": [{"type": "function", "function": {"name": "issue_refund", "parameters": {"type": "object"}}}]}
```

Anthropic `tool_use` / `tool_result` blocks work the same way. Optional fields: `success` (or `outcome`, `correct`), `expected_output`, `max_steps`, `context_window`, `model`. A file holding a bare list of messages is read as one run.
</details>

<details>
<summary><b>LangChain / LangGraph and OpenAI Agents SDK</b></summary>

- **LangGraph / LangChain:** pass `state["messages"]` to `RunRecorder` (message objects or `messages_to_dict` output). `ToolMessage(status="error")` and `invalid_tool_calls` are understood.
- **OpenAI Agents SDK / Responses API:** pass `result.to_input_list()`. `function_call`, `function_call_output` and `mcp_call` items become tool calls and results; reasoning items are skipped.

```python
result = await Runner.run(agent, task)
recorder.record(messages=result.to_input_list(), success=passed, id=task_id)
```
</details>

<details>
<summary><b>OpenTelemetry traces</b> (OTLP/JSON)</summary>

Spans that follow the [OpenTelemetry GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/) (`gen_ai.operation.name`, `gen_ai.tool.name`, `gen_ai.output.messages`, …) or [OpenInference](https://github.com/Arize-ai/openinference) (`openinference.span.kind`, `tool.name`, `llm.output_messages.*`, …). Each trace ID becomes one run; span status `ERROR` marks a failed step. Tool schemas recorded on tool spans (`tool.parameters`) are picked up automatically, so argument checks work without a separate tools file.
</details>

<details>
<summary><b>Tool definitions</b></summary>

`--tools` accepts OpenAI (`{"type": "function", "function": {...}}`), Anthropic (`{"name", "input_schema"}`), MCP (`{"name", "inputSchema"}`) or a plain `{name: schema}` mapping. Tools embedded in a run take precedence.
</details>

**Tip:** label runs with `success` whenever you can. Without labels, a run counts as failed only when a problem is detected, so silent wrong answers go unnoticed.

## How it compares

Tracing platforms such as Langfuse, Arize Phoenix and LangSmith **record** what agents do and let you browse it. agentmortem **reads** those records and tells you why runs failed and what to change first. Use them together: trace in production, run agentmortem on the failures. Session analytics for coding agents (token and cost dashboards) answer a different question: how much an agent costs, not why its runs fail.

## Limitations

- Detection is heuristic. Error and claim patterns are tuned for English (a few common Turkish error texts are also recognised); unusual error formats may be missed. Every finding cites its steps, so it is quick to verify.
- Without outcome labels or expected outputs, wrong answers from clean-looking runs cannot be detected.
- Multi-agent hand-offs are flattened into one run per trace; per-agent attribution is on the roadmap.

## Roadmap

- [ ] Per-agent attribution for multi-agent traces
- [ ] Native readers for LangSmith and Langfuse exports
- [ ] Optional LLM judge for answer correctness when no labels exist
- [ ] Diff two report runs: which failures a change fixed and which it introduced

## Related

[**ragtriage**](https://github.com/ilkerdevai/ragtriage): the same idea for RAG pipelines. It traces wrong answers to ingestion, chunking, retrieval, ranking or generation.

## Contributing

Misdiagnosed runs and new trace formats are the most valuable contributions. See [CONTRIBUTING.md](https://github.com/ilkerdevai/agentmortem/blob/main/CONTRIBUTING.md).

## License

[MIT](https://github.com/ilkerdevai/agentmortem/blob/main/LICENSE) © İlker Çelebi
