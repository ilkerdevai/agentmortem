import pytest

from agentmortem import analyze, load_runs, load_tools

EXPECTED = {
    "r01": None,
    "r02": None,
    "r03": "infra_error",
    "r04": "context_overflow",
    "r05": "unknown_tool",
    "r06": "invalid_arguments",
    "r07": "repeated_failure",
    "r08": "loop",
    "r09": "ignored_error",
    "r10": "hallucinated_action",
    "r11": "ungrounded_answer",
    "r12": "gave_up",
    "r13": "wrong_answer",
    "r14": "tool_failure",
}


@pytest.fixture
def report(demo_runs, demo_tools):
    return analyze(load_runs(demo_runs, tools=load_tools(demo_tools)))


def test_every_failure_type_is_found(report):
    assert {d.run.id: d.cause.code if d.cause else None for d in report.diagnoses} == EXPECTED


def test_summary(report):
    assert (report.total, report.passed, report.failed) == (14, 2, 12)
    assert report.by_stage() == {"Infrastructure": 1, "Context": 1, "Tool calls": 3, "Control flow": 2, "Answer": 5}
    assert report.wasted_calls == 5
    data = report.to_dict()
    assert data["summary"]["failed"] == 12 and len(data["runs"]) == 14
    assert [i.cause.stage for i in report.fix_plan()][:2] == ["Infrastructure", "Context"]


def test_explanations_carry_evidence(report):
    by_id = {d.run.id: d for d in report.diagnoses}
    assert "did it mean 'get_order'" in by_id["r05"].explanation
    assert "missing required 'order_id'" in by_id["r06"].explanation
    assert "3 times" in by_id["r07"].explanation
    assert "15.4" in by_id["r11"].explanation
    assert by_id["r08"].notes  # the step limit is reported as a consequence of the loop


def test_recovered_error_still_passes(report):
    r02 = next(d for d in report.diagnoses if d.run.id == "r02")
    assert r02.passed and r02.stats.tool_errors == 1
