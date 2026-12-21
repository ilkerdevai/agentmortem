"""Command-line interface: run, demo, causes, serve, mcp."""

from __future__ import annotations

import argparse
import contextlib
import sys
from importlib import resources
from pathlib import Path

from rich.console import Console

from . import __version__
from .causes import ALL_CAUSES
from .diagnose import Report, analyze
from .formats import FormatError, load_runs, load_tools
from .render import STAGE_COLORS, render_html, render_json, render_markdown, render_terminal


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agentmortem",
        description="Post-mortems for AI agent runs: find out why each run failed and what to fix first.",
    )
    p.add_argument("--version", action="version", version=f"agentmortem {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>")

    run = sub.add_parser("run", help="analyse agent runs (chat transcripts or OpenTelemetry traces)")
    run.add_argument("traces", type=Path, help="JSONL/JSON of runs, or an OTLP/JSON trace export (use - for stdin)")
    run.add_argument(
        "-t", "--tools", type=Path, help="tool definitions (OpenAI, Anthropic or MCP style) to check calls"
    )
    _common(run)

    demo = sub.add_parser("demo", help="analyse a built-in support agent with one failure of every kind")
    _common(demo)

    sub.add_parser("causes", help="list every failure type and its fixes")
    serve = sub.add_parser("serve", help='start the HTTP API (needs: pip install "agentmortem[server]")')
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    sub.add_parser("mcp", help='run the MCP server over stdio (needs: pip install "agentmortem[mcp]")')
    return p


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("-f", "--format", choices=("terminal", "markdown", "json", "html"), default="terminal")
    p.add_argument("-o", "--output", type=Path, help="write the report to a file instead of stdout")
    p.add_argument("--show", choices=("failed", "all", "none"), default="failed", help="which runs to list")
    p.add_argument("--save-json", type=Path, metavar="PATH", help="also write the JSON report here")
    p.add_argument("--save-markdown", type=Path, metavar="PATH", help="also write the Markdown report here")
    p.add_argument("--save-html", type=Path, metavar="PATH", help="also write the HTML report here")
    p.add_argument(
        "--fail-under",
        type=float,
        metavar="RATE",
        help="exit with status 1 when the success rate is below RATE (0-1), for CI",
    )


def _emit(report: Report, args: argparse.Namespace) -> None:
    if args.format == "terminal":
        if args.output:
            with args.output.open("w", encoding="utf-8") as f:
                render_terminal(report, Console(file=f, width=120), show=args.show)
        else:
            render_terminal(report, Console(), show=args.show)
        return
    text = {
        "json": lambda: render_json(report),
        "markdown": lambda: render_markdown(report, show=args.show),
        "html": lambda: render_html(report, show="all" if args.show == "failed" else args.show),
    }[args.format]()
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _analyse(args: argparse.Namespace, traces: Path, tools_path: Path | None) -> int:
    err = Console(stderr=True)
    tools = load_tools(tools_path) if tools_path else None
    report = analyze(load_runs(traces, tools=tools))
    _emit(report, args)
    if args.output:
        err.print(f"[green]✓[/] Report written to {args.output}")
    for path, make in (
        (args.save_json, lambda: render_json(report)),
        (args.save_markdown, lambda: render_markdown(report, show=args.show)),
        (args.save_html, lambda: render_html(report)),
    ):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(make(), encoding="utf-8")
            err.print(f"[green]✓[/] Saved {path}")
    if args.fail_under is not None and report.success_rate < args.fail_under:
        err.print(f"[red]✗[/] Success rate {report.success_rate:.0%} is below --fail-under {args.fail_under:.0%}")
        return 1
    return 0


def _causes() -> int:
    console = Console()
    for c in ALL_CAUSES:
        color = STAGE_COLORS.get(c.stage, "white")
        console.print(f"[bold]{c.title}[/]  [{color}]{c.stage}[/]  [dim]{c.code}[/]")
        console.print(f"  {c.summary}")
        for fix in c.fixes:
            console.print(f"  [{color}]→[/] {fix}")
        console.print()
    return 0


def _serve(host: str, port: int) -> int:
    try:
        import uvicorn

        from .server import app
    except ImportError:
        Console(stderr=True).print('[red]error:[/] the HTTP API needs: pip install "agentmortem[server]"')
        return 2
    uvicorn.run(app, host=host, port=port)
    return 0


def _mcp() -> int:
    try:
        from .mcp_server import main as run_mcp
    except ImportError:
        Console(stderr=True).print('[red]error:[/] the MCP server needs: pip install "agentmortem[mcp]"')
        return 2
    run_mcp()
    return 0


def _utf8_streams() -> None:
    """Windows consoles and pipes default to legacy code pages; reports use Unicode."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            with contextlib.suppress(ValueError, OSError):
                stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return _analyse(args, args.traces, args.tools)
        if args.command == "demo":
            base = resources.files("agentmortem") / "demo"
            return _analyse(args, Path(str(base / "runs.jsonl")), Path(str(base / "tools.json")))
        if args.command == "causes":
            return _causes()
        if args.command == "serve":
            return _serve(args.host, args.port)
        if args.command == "mcp":
            return _mcp()
    except FormatError as exc:
        Console(stderr=True).print(f"[red]error:[/] {exc}")
        return 2
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
