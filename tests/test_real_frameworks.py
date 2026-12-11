"""Output captured from real LangGraph and OpenAI Agents SDK runs (see scripts/capture/)."""

import pytest

from agentmortem import analyze, load_runs


def causes(path):
    return {d.run.id: (d.cause.code if d.cause else None) for d in analyze(load_runs(path)).diagnoses}


@pytest.mark.parametrize(
    "name",
    ["langgraph_openai_messages.jsonl", "langgraph_langchain_messages.jsonl"],
)
def test_langgraph_messages(fixtures, name):
    assert causes(fixtures / "real" / name) == {"lg-loop": "loop", "lg-ignored": "ignored_error"}


def test_langgraph_openinference_trace(fixtures):
    runs = load_runs(fixtures / "real" / "langgraph_openinference_otlp.json")
    assert all(len(r.id) == 32 for r in runs)  # base64 trace IDs are normalised to hex
    found = sorted(d.cause.code for d in analyze(runs).diagnoses if d.cause)
    assert found == ["ignored_error", "loop"]
    ignored = next(r for r in runs if len(r.tool_calls) == 1)
    assert ignored.steps[2].is_error and ignored.steps[2].content.startswith("Error: Order A-9001")


def test_openai_agents_items(fixtures):
    assert causes(fixtures / "real" / "openai_agents_items.jsonl") == {
        "oa-badargs": "tool_failure",
        "oa-ungrounded": "ungrounded_answer",
        "oa-ok": None,
    }


def test_openai_agents_trace_supplies_tool_schemas(fixtures):
    runs = load_runs(fixtures / "real" / "openai_agents_openinference_otlp.json")
    # Tool spans carry the schema of the tool they ran, so each run knows the tools it called.
    assert all(r.tools and {c.name for _, c in r.tool_calls} <= set(r.tools) for r in runs)
    bad = next(r for r in runs if r.tool_calls[0][1].name == "issue_refund")
    d = analyze([bad]).diagnoses[0]
    assert d.cause.code == "invalid_arguments" and "missing required 'order_id'" in d.explanation
