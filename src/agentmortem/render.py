"""Report output: terminal, Markdown, JSON and a self-contained HTML page."""

from __future__ import annotations

import json
from html import escape

from rich import box
from rich.console import Console, Group
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .diagnose import Diagnosis, Report

STAGE_COLORS = {
    "Infrastructure": "grey62",
    "Context": "magenta",
    "Tool calls": "dark_orange",
    "Control flow": "yellow",
    "Answer": "red",
    "Unknown": "grey50",
}
HTML_COLORS = {
    "Infrastructure": "#94a3b8",
    "Context": "#a855f7",
    "Tool calls": "#f97316",
    "Control flow": "#eab308",
    "Answer": "#ef4444",
    "Unknown": "#9ca3af",
}
BAR_WIDTH = 28


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _short(text: str, width: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1].rstrip() + "…"


def render_run(d: Diagnosis, console: Console) -> None:
    if d.cause:
        color = STAGE_COLORS.get(d.cause.stage, "white")
        tag = Text.assemble(("✗ ", "red"), (d.cause.title, f"bold {color}"))
    else:
        tag = Text.assemble(("✓ ", "green"), ("succeeded", "green"))
    pad = len(d.run.id) + 4
    console.print(
        Padding(Text.assemble((f"{d.run.id}  ", "dim"), (_short(d.run.task, 90) or "(no task)", "bold")), (0, 0, 0, 2))
    )
    console.print(Padding(tag, (0, 0, 0, pad)))
    if d.cause:
        console.print(Padding(Text(d.explanation), (0, 0, 0, pad + 2)))
        for note in d.notes[:3]:
            console.print(Padding(Text(f"also: {note}", style="dim italic"), (0, 0, 0, pad + 2)))
    console.print()


def render_terminal(
    report: Report,
    console: Console | None = None,
    show: str = "failed",
    max_fixes: int = 2,
    max_items: int | None = None,
) -> None:
    console = console or Console()
    rate_style = "green" if report.success_rate >= 0.8 else "yellow" if report.success_rate >= 0.5 else "red"
    head = Text.assemble(
        (f"{report.total}", "bold"),
        " runs   ",
        (f"{report.passed}", "bold green"),
        " succeeded   ",
        (f"{report.failed}", "bold red"),
        " failed   ",
        "success rate ",
        (_pct(report.success_rate), f"bold {rate_style}"),
    )
    sub = Text(f"{report.tool_calls} tool calls   {report.wasted_calls} wasted on loops and retries", style="dim")
    console.print(
        Panel(Group(head, sub), title="[bold]agentmortem[/]", title_align="left", box=box.ROUNDED, padding=(0, 2))
    )

    if not report.failed:
        if not report.total:
            console.print(Padding("[bold yellow]No runs found in the input.[/] Check the file and its format.", (1, 2)))
            return
        console.print(Padding("[bold green]Every run succeeded.[/] Nothing to investigate.", (1, 2)))
        return

    console.print(Padding("[bold]Where runs fail[/]", (1, 0, 0, 1)))
    stages = report.by_stage()
    peak = max(stages.values())
    bars = Table.grid(padding=(0, 2))
    bars.add_column(width=14)
    bars.add_column()
    bars.add_column(justify="right")
    for stage, count in stages.items():
        color = STAGE_COLORS.get(stage, "white")
        bars.add_row(
            Text(stage, style=color),
            Text("█" * max(1, round(BAR_WIDTH * count / peak)), style=color),
            Text(f"{count}  {_pct(count / report.failed)}", style="bold"),
        )
    console.print(Padding(bars, (0, 0, 0, 3)))

    console.print(Padding("[bold]Fix first[/]", (1, 0, 0, 1)))
    plan = report.fix_plan()
    for n, item in enumerate(plan[:max_items], 1):
        color = STAGE_COLORS.get(item.cause.stage, "white")
        plural = "run" if item.count == 1 else "runs"
        ids = ", ".join(item.run_ids[:6]) + (", …" if item.count > 6 else "")
        console.print(
            Padding(
                Text.assemble(
                    (f" {n}. ", "bold"),
                    (item.cause.title, "bold"),
                    "  ",
                    (item.cause.stage, color),
                    (f" · {item.count} {plural} ({ids})", "dim"),
                ),
                (0, 0, 0, 2),
            )
        )
        for fix in item.cause.fixes[:max_fixes]:
            console.print(Padding(Text.assemble(("→ ", color), fix), (0, 0, 0, 7)))

    if max_items is not None and len(plan) > max_items:
        console.print(Padding(f"[dim]… and {len(plan) - max_items} more[/]", (0, 0, 0, 5)))

    rows = [] if show == "none" else report.diagnoses if show == "all" else report.failures
    if rows:
        console.print(Padding("[bold]Runs[/]", (1, 0, 0, 1)))
        for d in rows:
            render_run(d, console)


def render_markdown(report: Report, show: str = "failed") -> str:
    out = [
        "# Agent post-mortem",
        "",
        f"**{report.total} runs · {report.passed} succeeded · {report.failed} failed · "
        f"success rate {_pct(report.success_rate)}**",
        "",
        f"{report.tool_calls} tool calls · {report.wasted_calls} wasted on loops and retries",
        "",
    ]
    if not report.failed:
        if not report.total:
            return "\n".join([*out, "No runs found in the input. Check the file and its format."]) + "\n"
        return "\n".join([*out, "Every run succeeded. Nothing to investigate."]) + "\n"
    out += ["## Where runs fail", "", "| Stage | Failures | Share |", "|---|---:|---:|"]
    for stage, count in report.by_stage().items():
        out.append(f"| {stage} | {count} | {_pct(count / report.failed)} |")
    out += ["", "## Fix first", ""]
    for n, item in enumerate(report.fix_plan(), 1):
        out.append(
            f"{n}. **{item.cause.title}** ({item.cause.stage}) · {item.count} "
            f"{'run' if item.count == 1 else 'runs'}: {', '.join(item.run_ids)}  "
        )
        out.append(f"   {item.cause.summary}")
        out.extend(f"   - {fix}" for fix in item.cause.fixes)
    rows = [] if show == "none" else report.diagnoses if show == "all" else report.failures
    if rows:
        out += ["", "## Runs", "", "| run | task | root cause | why |", "|---|---|---|---|"]
        for d in rows:
            cells = [d.run.id, _short(d.run.task, 70), d.cause.title if d.cause else "succeeded", d.explanation]
            out.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    return "\n".join(out) + "\n"


def render_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"


_CSS = """
:root{--bg:#fbfbfa;--fg:#1c1c1a;--muted:#6b6b66;--line:#e7e6e1;--card:#fff;--ok:#16a34a;--bad:#dc2626}
@media (prefers-color-scheme:dark){:root{--bg:#111110;--fg:#ececea;--muted:#9a9a94;--line:#2a2a27;--card:#181817}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:940px;margin:0 auto;padding:48px 24px 80px}
h1{font-size:15px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 6px}
h2{font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:44px 0 14px}
.big{font-size:40px;font-weight:700;letter-spacing:-.02em;margin:0}.big small{font-size:18px;color:var(--muted)}
.stats{display:flex;gap:28px;margin-top:22px;flex-wrap:wrap}.stat b{display:block;font-size:22px}
.stat span{color:var(--muted);font-size:13px}
.bar{display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--line);margin:4px 0 12px}
.legend{display:flex;gap:18px;flex-wrap:wrap;font-size:13px;color:var(--muted)}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}
.fix{background:var(--card);border:1px solid var(--line);border-left:4px solid;border-radius:12px;
padding:16px 18px;margin-bottom:10px}.fix h3{margin:0;font-size:16px}.fix p{margin:4px 0 8px;color:var(--muted)}
.fix ul{margin:0;padding-left:18px}.count{float:right;color:var(--muted);font-size:13px}
.tag{font-size:12px;font-weight:600;padding:2px 8px;border-radius:99px;margin-left:8px;color:#fff}
details{background:var(--card);border:1px solid var(--line);border-radius:12px;margin-bottom:8px}
summary{cursor:pointer;padding:12px 16px;list-style:none;display:flex;gap:12px;align-items:baseline}
summary::-webkit-details-marker{display:none}.id{color:var(--muted);font:12px ui-monospace,Menlo,monospace}
.q{flex:1}.res{font-size:13px;font-weight:600;white-space:nowrap}.body{padding:0 16px 16px 16px}
.why{border-left:3px solid var(--line);padding-left:12px;margin:6px 0 12px}
.step{font:12.5px/1.5 ui-monospace,Menlo,monospace;border:1px solid var(--line);border-radius:8px;
padding:6px 10px;margin:5px 0;white-space:pre-wrap;word-break:break-word}
.step.hit{border-color:#ef4444}.step .k{color:var(--muted)}.step.err{background:rgba(239,68,68,.06)}
footer{margin-top:56px;color:var(--muted);font-size:13px}a{color:inherit}
"""


def _step_html(d: Diagnosis) -> str:
    from .detect import tool_error

    hits = {i for f in d.findings for i in f.steps}
    rows = []
    for s in d.run.steps:
        if s.kind == "system":
            continue
        cls = "step" + (" hit" if s.index in hits else "") + (" err" if s.kind == "tool" and tool_error(s) else "")
        if s.kind == "assistant" and s.tool_calls:
            body = "\n".join(
                f"→ {escape(c.name)}({escape(_short(c.raw_arguments or json.dumps(c.arguments), 160))})"
                for c in s.tool_calls
            )
            label = "call"
        elif s.kind == "tool":
            body, label = escape(_short(s.content, 300)), f"{s.tool_name or 'tool'} result"
        else:
            body, label = escape(_short(s.content, 400)), s.kind
        rows.append(f"<div class='{cls}'><span class='k'>#{s.index} {escape(label)}</span>\n{body}</div>")
    return "".join(rows)


def render_html(report: Report, show: str = "all") -> str:
    color = "var(--ok)" if report.success_rate >= 0.8 else "#d97706" if report.success_rate >= 0.5 else "var(--bad)"
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>Agent post-mortem · {_pct(report.success_rate)}</title><style>{_CSS}</style></head><body><main>",
        "<h1>agentmortem report</h1>",
        f"<p class='big' style='color:{color}'>{_pct(report.success_rate)} <small>of runs succeeded</small></p>",
        "<div class='stats'>",
        *(
            f"<div class='stat'><b>{v}</b><span>{k}</span></div>"
            for k, v in (
                ("runs", report.total),
                ("succeeded", report.passed),
                ("failed", report.failed),
                ("tool calls", report.tool_calls),
                ("wasted calls", report.wasted_calls),
            )
        ),
        "</div>",
    ]
    if report.failed:
        stages = report.by_stage()
        parts.append("<h2>Where runs fail</h2><div class='bar'>")
        parts += [
            f"<div title='{s}: {c}' style='width:{100 * c / report.failed:.2f}%;background:{HTML_COLORS[s]}'></div>"
            for s, c in stages.items()
        ]
        parts.append("</div><div class='legend'>")
        parts += [
            f"<span><i class='dot' style='background:{HTML_COLORS[s]}'></i>{s} · {c} ({_pct(c / report.failed)})</span>"
            for s, c in stages.items()
        ]
        parts.append("</div><h2>Fix first</h2>")
        for item in report.fix_plan():
            c = HTML_COLORS[item.cause.stage]
            fixes = "".join(f"<li>{escape(f)}</li>" for f in item.cause.fixes)
            parts.append(
                f"<div class='fix' style='border-left-color:{c}'><span class='count'>{item.count} "
                f"{'run' if item.count == 1 else 'runs'} · {escape(', '.join(item.run_ids))}</span>"
                f"<h3>{escape(item.cause.title)}<span class='tag' style='background:{c}'>{item.cause.stage}</span></h3>"
                f"<p>{escape(item.cause.summary)}</p><ul>{fixes}</ul></div>"
            )
    rows = [] if show == "none" else report.diagnoses if show == "all" else report.failures
    if rows:
        parts.append("<h2>Runs</h2>")
    for d in rows:
        if d.cause:
            res = f"<span class='res' style='color:{HTML_COLORS[d.cause.stage]}'>{escape(d.cause.title)}</span>"
        else:
            res = "<span class='res' style='color:var(--ok)'>succeeded</span>"
        why = escape(d.explanation) + "".join(f"<br><i>also: {escape(n)}</i>" for n in d.notes[:3])
        parts.append(
            f"<details><summary><span class='id'>{escape(d.run.id)}</span>"
            f"<span class='q'>{escape(_short(d.run.task, 110) or '(no task)')}</span>{res}</summary>"
            f"<div class='body'><div class='why'>{why}</div>{_step_html(d)}</div></details>"
        )
    parts.append(
        "<footer>Generated by <a href='https://github.com/ilkerdevai/agentmortem'>agentmortem</a>"
        "</footer></main></body></html>\n"
    )
    return "".join(parts)
