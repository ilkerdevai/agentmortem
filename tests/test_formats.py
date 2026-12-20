import json

import pytest

from agentmortem import FormatError, analyze, load_runs, load_tools, runs_from_data


def test_genai_semconv_otlp(fixtures):
    runs = load_runs(fixtures / "genai_otlp.json")
    assert [r.id for r in runs] == ["aaaa", "bbbb"]
    first = runs[0]
    assert first.task.startswith("Change the address")
    assert [s.kind for s in first.steps] == ["user", "assistant", "tool", "assistant"]
    assert first.steps[2].is_error and first.steps[1].input_tokens == 812
    report = analyze(runs)
    assert [d.cause.code if d.cause else None for d in report.diagnoses] == ["ignored_error", None]


def test_openinference_otlp_does_not_double_count_calls(fixtures):
    run = load_runs(fixtures / "openinference_otlp.json")[0]
    assert len(run.tool_calls) == 3
    d = analyze([run]).diagnoses[0]
    assert d.cause.code == "loop"
    assert any("step limit" in n for n in d.notes)


def test_anthropic_messages(fixtures):
    run = load_runs(fixtures / "anthropic.json")[0]
    assert run.tools == {
        "get_weather": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}
    }
    assert run.steps[2].kind == "tool" and run.steps[2].tool_name == "get_weather" and run.steps[2].is_error
    assert analyze([run]).diagnoses[0].cause.code == "invalid_arguments"


def test_bare_message_list_and_single_run():
    msgs = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
    assert len(runs_from_data(msgs)) == 1
    assert runs_from_data({"messages": msgs})[0].final_answer == "hello"
    assert runs_from_data({"runs": [{"messages": msgs, "outcome": "pass"}]})[0].success is True


def test_invalid_json_arguments_are_kept():
    run = runs_from_data(
        [
            {
                "messages": [
                    {"role": "user", "content": "x"},
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {"id": "1", "type": "function", "function": {"name": "f", "arguments": "{bad json"}}
                        ],
                    },
                    {"role": "tool", "tool_call_id": "1", "content": "ok"},
                    {"role": "assistant", "content": "done"},
                ]
            }
        ]
    )[0]
    call = run.tool_calls[0][1]
    assert call.arguments is None and not call.arguments_valid_json
    assert analyze([run]).diagnoses[0].cause.code == "invalid_arguments"


def test_errors(tmp_path):
    with pytest.raises(FormatError, match="not found"):
        load_runs(tmp_path / "nope.jsonl")
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"messages": []}\n{oops\n')
    with pytest.raises(FormatError, match=":2:"):
        load_runs(bad)
    with pytest.raises(FormatError, match="messages"):
        runs_from_data([{"nothing": 1}])
    with pytest.raises(FormatError, match="role"):
        runs_from_data([{"messages": [{"role": "robot", "content": "?"}]}])
    with pytest.raises(FormatError):
        runs_from_data({"weird": True})
    empty = tmp_path / "tools.json"
    empty.write_text("[]")
    with pytest.raises(FormatError, match="no tool"):
        load_tools(empty)


def test_tools_file_shapes(tmp_path, demo_tools):
    assert "issue_refund" in load_tools(demo_tools)
    mcp_style = tmp_path / "mcp.json"
    mcp_style.write_text(json.dumps({"tools": [{"name": "search", "inputSchema": {"type": "object"}}]}))
    assert load_tools(mcp_style) == {"search": {"type": "object"}}


def test_files_with_a_utf8_bom_load(tmp_path):
    """Windows tools (PowerShell redirects, Excel exports) prepend a BOM."""
    from agentmortem import load_runs, load_tools

    run = {"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]}
    runs = tmp_path / "runs.jsonl"
    runs.write_bytes(b"\xef\xbb\xbf" + json.dumps(run).encode() + b"\n")
    assert len(load_runs(runs)) == 1

    as_json = tmp_path / "runs.json"
    as_json.write_bytes(b"\xef\xbb\xbf" + json.dumps([run]).encode())
    assert len(load_runs(as_json)) == 1

    tools = tmp_path / "tools.json"
    tools.write_bytes(b"\xef\xbb\xbf" + json.dumps([{"name": "t", "parameters": {"type": "object"}}]).encode())
    assert "t" in load_tools(tools)
