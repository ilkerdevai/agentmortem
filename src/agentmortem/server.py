"""HTTP API. Install with ``pip install "agentmortem[server]"`` and run ``agentmortem serve``.

Interactive docs are served at ``/docs``.
"""

from __future__ import annotations

import os
from typing import Any, Literal

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import HTMLResponse, PlainTextResponse
    from pydantic import BaseModel, Field
except ImportError as exc:  # pragma: no cover
    raise ImportError('The HTTP API needs extra packages: pip install "agentmortem[server]"') from exc

from . import __version__
from .causes import ALL_CAUSES
from .diagnose import Report, analyze
from .formats import FormatError, runs_from_data
from .formats.messages import tools_from_definitions
from .render import render_html, render_markdown


class AnalyzeRequest(BaseModel):
    runs: Any = Field(
        description="A list of runs ({messages, tools?, success?, expected_output?}) or an OTLP/JSON trace export.",
        json_schema_extra={
            "examples": [
                [
                    {
                        "id": "r1",
                        "success": False,
                        "messages": [
                            {"role": "user", "content": "Email me my invoice."},
                            {"role": "assistant", "content": "I've sent the invoice to your email."},
                        ],
                    }
                ]
            ]
        },
    )
    tools: Any | None = Field(None, description="Tool definitions applied to every run (OpenAI, Anthropic or MCP).")


def create_app(max_runs: int | None = None) -> FastAPI:
    limit = max_runs or int(os.environ.get("AGENTMORTEM_MAX_RUNS", "2000"))
    app = FastAPI(
        title="agentmortem",
        version=__version__,
        description="Post-mortems for AI agent runs: why each run failed and what to fix first.",
    )

    def run(req: AnalyzeRequest) -> Report:
        try:
            runs = runs_from_data(req.runs)
        except FormatError as exc:
            raise HTTPException(422, str(exc)) from None
        if not runs:
            raise HTTPException(422, "no runs found")
        if len(runs) > limit:
            raise HTTPException(413, f"at most {limit} runs per request")
        tools = tools_from_definitions(req.tools)
        if tools:
            for r in runs:
                r.tools = {**tools, **(r.tools or {})}
        return analyze(runs)

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/v1/causes", tags=["meta"])
    def causes() -> list[dict[str, Any]]:
        return [
            {"code": c.code, "title": c.title, "stage": c.stage, "summary": c.summary, "fixes": list(c.fixes)}
            for c in ALL_CAUSES
        ]

    @app.post("/v1/analyze", tags=["analyze"])
    def analyze_json(req: AnalyzeRequest) -> dict[str, Any]:
        """Diagnose every run and return the full report as JSON."""
        return run(req).to_dict()

    @app.post("/v1/analyze/markdown", tags=["analyze"], response_class=PlainTextResponse)
    def analyze_markdown(req: AnalyzeRequest, show: Literal["failed", "all", "none"] = "failed") -> str:
        return render_markdown(run(req), show=show)

    @app.post("/v1/analyze/html", tags=["analyze"], response_class=HTMLResponse)
    def analyze_html(req: AnalyzeRequest, show: Literal["failed", "all", "none"] = "all") -> str:
        return render_html(run(req), show=show)

    return app


app = create_app()
