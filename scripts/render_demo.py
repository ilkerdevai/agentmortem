"""Render the README hero image: `python scripts/render_demo.py`."""

from pathlib import Path

from rich.console import Console
from rich.terminal_theme import MONOKAI

from agentmortem import analyze, load_runs, load_tools
from agentmortem.render import render_run, render_terminal

DEMO = Path(__file__).resolve().parents[1] / "src" / "agentmortem" / "demo"
OUT = Path(__file__).resolve().parents[1] / "docs" / "demo.svg"

report = analyze(load_runs(DEMO / "runs.jsonl", tools=load_tools(DEMO / "tools.json")))
console = Console(record=True, width=92, force_terminal=True, color_system="truecolor")
console.print("[bold green]$[/] agentmortem run runs.jsonl --tools tools.json\n")
render_terminal(report, console, show="none", max_fixes=1, max_items=5)
console.print("\n [bold]Runs[/]  [dim](3 of 12 failures shown)[/]")
for d in report.diagnoses:
    if d.run.id in {"r06", "r09", "r10"}:
        render_run(d, console)
OUT.parent.mkdir(exist_ok=True)
console.save_svg(str(OUT), title="agentmortem", theme=MONOKAI)
print(f"wrote {OUT}")
