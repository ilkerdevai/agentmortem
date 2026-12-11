---
name: diagnose-agent
description: Find out why an AI agent's runs fail. Traces each failed run to tool calls, loops, context, infra or answer problems with agentmortem, then fixes the agent.
---

# Run a post-mortem on AI agent runs with agentmortem

Use this when someone's tool-using agent (LangGraph, OpenAI Agents SDK, CrewAI, a custom loop,
an MCP client…) fails tasks, loops, calls tools wrongly, or claims things it did not do, or when
they want to know what to fix first.

agentmortem reads agent runs and gives each failed run one root cause:

| Stage | Root causes |
|---|---|
| Infrastructure | rate limits, timeouts, 5xx errors that were never recovered |
| Context | context window overflow, truncated output |
| Tool calls | invented tool names, invalid or malformed arguments |
| Control flow | unchanged retries of a failing call, loops, step limit reached |
| Answer | ignored tool errors, claimed-but-never-taken actions, ungrounded numbers, giving up, wrong answer |

## 1. Make sure agentmortem is available

```bash
agentmortem --version || pip install agentmortem
```

If the `analyze_file` / `analyze_runs` MCP tools from the agentmortem server are connected, you can
call them instead of the CLI.

## 2. Get the runs

Pick the cheapest route; see [references/input-format.md](references/input-format.md) for details.

- **OpenTelemetry already on** (OpenAI Agents SDK, OpenLLMetry, Phoenix/OpenInference instrumentors):
  export the traces as OTLP/JSON. Each trace becomes one run.
- **The agent keeps its message list** (most frameworks do): save each run's messages with
  `agentmortem.RunRecorder`, plus `success=True/False` when the outcome is known.
- **Also pass the tool definitions** (`--tools tools.json`, OpenAI, Anthropic or MCP shape). Without
  them, invalid-argument and unknown-tool checks rely on error messages only.
- Outcome labels or `expected_output` make the verdicts reliable. Without them, a run counts as
  failed only when a problem is detected.

## 3. Run the post-mortem

```bash
agentmortem run runs.jsonl --tools tools.json --show all -f markdown
```

Use `-f json` for every finding with step numbers, or `--save-html report.html` for a page to share.

## 4. Explain and fix

1. Lead with the success rate, the stage breakdown and the "Fix first" list. Upstream causes
   (infrastructure, context, tool calls) explain downstream symptoms, so fix them first.
2. Before recommending a change, open two or three failing runs and read the cited steps to confirm
   the diagnosis. The checks are heuristics; say so when a verdict looks wrong.
3. Map each root cause to a concrete change in the user's agent using
   [references/fix-playbook.md](references/fix-playbook.md): tool schemas and descriptions, error
   messages returned by tools, loop guards, context management, or prompt rules.
4. Re-run the same scenarios after each change and report the success-rate delta.

## 5. Keep it from regressing

```bash
agentmortem run runs.jsonl --tools tools.json --fail-under 0.9 --save-html report.html
```

or the GitHub Action `ilkerdevai/agentmortem@v0` with `traces`, `tools` and `fail-under` inputs.
