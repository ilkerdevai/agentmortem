from agentmortem import analyze, runs_from_data
from agentmortem.detect import tool_error
from agentmortem.models import Step
from agentmortem.schema import validate


def run(*messages, **kw):
    return runs_from_data([{"messages": list(messages), **kw}])[0]


def call(i, name, args):
    import json

    return {"id": str(i), "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def A(content=None, calls=None, **kw):
    m = {"role": "assistant", "content": content, **kw}
    if calls:
        m["tool_calls"] = calls
    return m


def T(i, content, **kw):
    return {"role": "tool", "tool_call_id": str(i), "content": content, **kw}


U = {"role": "user", "content": "please help"}


def cause(r):
    d = analyze([r]).diagnoses[0]
    return d.cause.code if d.cause else None


def test_tool_error_heuristics():
    s = lambda c, e=None: Step(0, "tool", c, is_error=e)  # noqa: E731
    assert tool_error(s('{"error": "nope"}'))
    assert tool_error(s('{"success": false}'))
    assert tool_error(s("Traceback (most recent call last): ..."))
    assert tool_error(s("ValueError: bad"))
    assert tool_error(s("HTTP 404 page"))
    assert not tool_error(s('{"results": ["an error message about errors"]}'))
    assert not tool_error(s("Found 3 orders"))
    assert not tool_error(s("anything", e=False))
    assert tool_error(s("fine", e=True))


def test_schema_validation():
    schema = {
        "type": "object",
        "properties": {
            "n": {"type": "integer", "minimum": 1},
            "kind": {"enum": ["a", "b"]},
            "tags": {"type": "array", "items": {"type": "string"}},
            "meta": {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
        },
        "required": ["n"],
    }
    assert validate({"n": 2, "kind": "a", "tags": ["t"], "meta": {"x": "y"}}, schema) == []
    problems = validate({"n": 0, "kind": "c", "tags": [1], "meta": {}, "extra": 1}, schema)
    text = " | ".join(problems)
    for expected in ("below the minimum", "not one of", "tags[0]", "missing required 'meta.x'", "unknown argument"):
        assert expected in text
    assert validate({"n": True}, schema) == ["'n' should be integer, got bool"]
    assert validate("x", {"type": "object"}) == ["'arguments' should be object, got str"]
    assert validate({"any": 1}, {"type": "object", "additionalProperties": True, "properties": {}}) == []


def test_infra_error_recovered_is_not_blamed():
    r = run(
        U,
        A(calls=[call(1, "f", {})]),
        T(1, "Error: 429 Too Many Requests"),
        A(calls=[call(2, "f", {})]),
        T(2, "ok: 3 items"),
        A("There are 3 items."),
    )
    assert cause(r) is None


def test_context_overflow_from_error_and_window():
    r = run(U, A(calls=[call(1, "f", {})]), T(1, "Error: context_length_exceeded"), A("sorry"), success=False)
    assert cause(r) == "context_overflow"
    r2 = run(U, A("partial", usage={"prompt_tokens": 99000}), success=False, context_window=100000)
    assert cause(r2) == "context_overflow"


def test_unknown_tool_without_schemas_uses_error_text():
    r = run(U, A(calls=[call(1, "launch", {})]), T(1, "Unknown tool: launch"), A("I can't do that"), success=False)
    assert cause(r) == "unknown_tool"


def test_period_two_loop():
    msgs = [U]
    for i in range(3):
        msgs += [A(calls=[call(2 * i, "a", {})]), T(2 * i, "x"), A(calls=[call(2 * i + 1, "b", {})]), T(2 * i + 1, "y")]
    msgs.append(A("still looking"))
    r = run(*msgs, success=False)
    d = analyze([r]).diagnoses[0]
    assert d.cause.code == "loop" and "a → b" in d.explanation


def test_step_limit_when_run_ends_mid_tool_use():
    r = run(U, A(calls=[call(1, "f", {"q": 1})]), T(1, "partial"), A(calls=[call(2, "g", {})]), T(2, "more"))
    assert cause(r) == "step_limit"


def test_acknowledged_error_is_a_tool_failure_not_an_ignored_one():
    r = run(
        U,
        A(calls=[call(1, "f", {})]),
        T(1, '{"error": "denied"}'),
        A("I couldn't complete that because access was denied."),
    )
    d = analyze([r]).diagnoses[0]
    assert d.cause.code == "tool_failure" and not d.passed


def test_generic_agents_sdk_error_text_counts_as_error():
    r = run(
        U,
        A(calls=[call(1, "f", {})]),
        T(1, "An error occurred while running the tool."),
        A("Unfortunately I couldn't do that."),
    )
    assert cause(r) == "tool_failure"


def test_hallucinated_action_needs_a_claim():
    assert cause(run(U, A("I've booked your table for 8pm."), success=False)) == "hallucinated_action"
    assert cause(run(U, A("Paris is the capital of France."), success=True)) is None


def test_unlabeled_runs_fail_only_on_findings():
    assert cause(run(U, A("Hello there!"))) is None
    assert cause(run(U, A("Your refund has been processed."))) == "hallucinated_action"


def test_expected_output_decides_outcome():
    r = run(U, A("The answer is 42."), expected_output="42")
    assert analyze([r]).diagnoses[0].passed
    r2 = run(U, A("The answer is 41."), expected_output="42")
    d = analyze([r2]).diagnoses[0]
    assert not d.passed and d.outcome_source == "expected_output" and "41" in d.explanation


def test_label_success_keeps_findings_as_notes():
    r = run(U, A(calls=[call(1, "f", {})]), T(1, "price 10.50"), A("It costs $99.99."), success=True)
    d = analyze([r]).diagnoses[0]
    assert d.passed and any("99.99" in n for n in d.notes)
