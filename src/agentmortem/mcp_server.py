"""MCP server, so Claude, Cursor and other MCP clients can run post-mortems on agent runs.

Install with ``pip install "agentmortem[mcp]"`` and register ``agentmortem mcp`` as a stdio server.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # pragma: no cover - mcp 1.x
    try:
        from mcp.server.fastmcp import FastMCP as _Server  # type: ignore[no-redef,attr-defined,unused-ignore]
    except ImportError as exc:
        raise ImportError('The MCP server needs extra packages: pip install "agentmortem[mcp]"') from exc

try:
    from mcp.types import ToolAnnotations

    READ_ONLY: Any = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
except ImportError:  # pragma: no cover
    READ_ONLY = None

from .causes import ALL_CAUSES
from .diagnose import Report, analyze
from .formats import FormatError, load_runs, load_tools, runs_from_data
from .formats.messages import tools_from_definitions
from .render import render_json, render_markdown

INPUT_FORMAT = """\
agentmortem reads agent runs in any of these shapes:

1. Chat transcripts, one run per JSON line (OpenAI or Anthropic message format):
   {"id": "r1", "success": false,
    "messages": [{"role": "user", ...}, {"role": "assistant", "tool_calls": [...]},
                 {"role": "tool", "tool_call_id": "...", "content": "..."}, ...],
    "tools": [<OpenAI/Anthropic tool definitions>]}           # optional, enables argument checks
   Optional fields: success (bool), expected_output, max_steps, context_window.

2. OpenTelemetry traces exported as OTLP/JSON, using the GenAI semantic conventions
   (gen_ai.*) or OpenInference attributes. Each trace becomes one run.

3. LangChain / LangGraph messages (type "human"/"ai"/"tool") and OpenAI Agents SDK / Responses API
   items (function_call, function_call_output, mcp_call) in place of chat messages.

4. A bare list of messages is treated as a single run.
"""

server = _Server(
    name="agentmortem",
    instructions=(
        "agentmortem explains why AI agent runs failed: infrastructure errors, context overflow, invalid "
        "or invented tool calls, loops, ignored errors, claimed-but-never-taken actions, and ungrounded "
        "answers, with concrete fixes. Use analyze_file for traces on disk, analyze_runs for runs you "
        "build in the conversation, and input_format to learn the accepted shapes."
    ),
)


def _out(report: Report, fmt: str, show: str) -> str:
    return render_json(report) if fmt == "json" else render_markdown(report, show=show)


@server.tool(annotations=READ_ONLY)
def analyze_file(
    traces_path: str,
    tools_path: str | None = None,
    format: Literal["markdown", "json"] = "markdown",
    show: Literal["failed", "all", "none"] = "failed",
) -> str:
    """Run a post-mortem on agent runs saved on disk (transcripts JSONL/JSON or OTLP/JSON traces).

    Args:
        traces_path: Absolute path to the runs file.
        tools_path: Optional absolute path to tool definitions; enables argument and unknown-tool checks.
        format: "markdown" for a readable report, "json" for every finding per run.
        show: Which runs to list in the markdown report.
    """
    try:
        tools = load_tools(Path(tools_path).expanduser()) if tools_path else None
        runs = load_runs(Path(traces_path).expanduser(), tools=tools)
    except FormatError as exc:
        return f"Error: {exc}\n\n{INPUT_FORMAT}"
    return _out(analyze(runs), format, show)


@server.tool(annotations=READ_ONLY)
def analyze_runs(
    runs: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    format: Literal["markdown", "json"] = "markdown",
    show: Literal["failed", "all", "none"] = "failed",
) -> str:
    """Run a post-mortem on agent runs passed inline.

    Args:
        runs: Runs as {"messages": [...], "success"?: bool, "tools"?: [...]}, or OTLP/JSON spans.
        tools: Optional tool definitions applied to every run.
        format: "markdown" for a readable report, "json" for every finding per run.
        show: Which runs to list in the markdown report.
    """
    try:
        parsed = runs_from_data(runs)
    except FormatError as exc:
        return f"Error: {exc}\n\n{INPUT_FORMAT}"
    defs = tools_from_definitions(tools)
    if defs:
        for r in parsed:
            r.tools = {**defs, **(r.tools or {})}
    return _out(analyze(parsed), format, show)


@server.tool(annotations=READ_ONLY)
def input_format() -> str:
    """Explain the run formats agentmortem accepts."""
    return INPUT_FORMAT


@server.tool(annotations=READ_ONLY)
def list_failure_types() -> str:
    """List every failure type agentmortem detects, with its stage and recommended fixes."""
    lines = []
    for c in ALL_CAUSES:
        lines += [f"## {c.title} ({c.stage}, `{c.code}`)", c.summary, *(f"- {f}" for f in c.fixes), ""]
    return "\n".join(lines)


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
