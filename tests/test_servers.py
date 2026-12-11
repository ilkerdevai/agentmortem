import asyncio
import json
import sys

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentmortem.server import create_app


@pytest.fixture
def client():
    return TestClient(create_app(max_runs=20))


@pytest.fixture
def payload(demo_runs, demo_tools):
    return {
        "runs": [json.loads(x) for x in demo_runs.read_text(encoding="utf-8").splitlines()],
        "tools": json.loads(demo_tools.read_text(encoding="utf-8")),
    }


def test_http_api(client, payload, fixtures):
    assert client.get("/health").json()["status"] == "ok"
    assert "loop" in [c["code"] for c in client.get("/v1/causes").json()]
    r = client.post("/v1/analyze", json=payload)
    assert r.status_code == 200 and r.json()["summary"]["failed"] == 11
    assert client.post("/v1/analyze/markdown?show=none", json=payload).text.startswith("# Agent post-mortem")
    assert "text/html" in client.post("/v1/analyze/html", json=payload).headers["content-type"]
    otlp = json.loads((fixtures / "genai_otlp.json").read_text(encoding="utf-8"))
    assert client.post("/v1/analyze", json={"runs": otlp}).json()["summary"]["runs"] == 2


def test_http_validation(client, payload):
    assert client.post("/v1/analyze", json={"runs": []}).status_code == 422
    assert client.post("/v1/analyze", json={"runs": [{"x": 1}]}).status_code == 422
    assert client.post("/v1/analyze", json={"runs": payload["runs"] * 2}).status_code == 413


def test_mcp_tools(demo_runs, demo_tools):
    pytest.importorskip("mcp")
    from agentmortem import mcp_server

    names = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
    assert names == {"analyze_file", "analyze_runs", "input_format", "list_failure_types"}
    assert "Invalid tool arguments" in mcp_server.analyze_file(str(demo_runs), str(demo_tools))
    assert json.loads(mcp_server.analyze_file(str(demo_runs), format="json"))["summary"]["runs"] == 13
    md = mcp_server.analyze_runs(
        [{"messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "I've emailed you."}]}]
    )
    assert "Claimed an action" in md
    assert mcp_server.analyze_runs([{"bad": 1}]).startswith("Error:")
    assert mcp_server.analyze_file("/nope.jsonl").startswith("Error:")
    assert "OTLP" in mcp_server.input_format() and "Stuck in a loop" in mcp_server.list_failure_types()


def test_mcp_stdio_handshake():
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "agentmortem", "mcp"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            return (await s.call_tool("input_format", {})).content[0].text

    assert "messages" in asyncio.run(go())


def test_recorder_roundtrip(tmp_path):
    from types import SimpleNamespace

    from agentmortem import RunRecorder, analyze, load_runs

    path = tmp_path / "runs" / "r.jsonl"
    rec = RunRecorder(path, append=False)
    msg = SimpleNamespace(model_dump=lambda exclude_none: {"role": "assistant", "content": "I've refunded you."})
    rec.record(messages=[{"role": "user", "content": "refund"}, msg], success=False, id="t1", model="m")
    runs = load_runs(path)
    assert runs[0].id == "t1" and runs[0].metadata["model"] == "m"
    assert analyze(runs).diagnoses[0].cause.code == "hallucinated_action"
