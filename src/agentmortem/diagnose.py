"""From a run to a verdict and a root cause; from many runs to a report."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from . import causes as C
from .causes import STAGES, Cause
from .detect import Finding, detect_all, tool_error
from .models import Run
from .text import coverage, numbers


@dataclass
class RunStats:
    steps: int
    tool_calls: int
    tool_errors: int
    wasted_calls: int
    input_tokens: int | None
    output_tokens: int | None


@dataclass
class Diagnosis:
    run: Run
    verdict: str  # "pass" | "fail"
    cause: Cause | None
    explanation: str
    findings: list[Finding]
    stats: RunStats
    outcome_source: str  # "label" | "expected_output" | "detected"
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.verdict == "pass"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.run.id,
            "task": self.run.task,
            "final_answer": self.run.final_answer,
            "verdict": self.verdict,
            "cause": self.cause.code if self.cause else None,
            "stage": self.cause.stage if self.cause else None,
            "explanation": self.explanation,
            "outcome_source": self.outcome_source,
            "findings": [
                {
                    "cause": f.cause.code,
                    "steps": f.steps,
                    "message": f.message,
                    **({"details": f.details} if f.details else {}),
                }
                for f in self.findings
            ],
            "stats": self.stats.__dict__,
            "notes": self.notes,
        }


def answer_matches(expected: str, answer: str | None) -> bool:
    if not answer:
        return False
    if numbers(expected) and not numbers(expected) <= numbers(answer):
        return False
    return coverage(expected, answer) >= 0.8


def _stats(run: Run, findings: list[Finding]) -> RunStats:
    wasted = 0
    for f in findings:
        if f.cause.code in ("loop", "repeated_failure"):
            count = f.details.get("count", len(f.steps))
            wasted = max(wasted, (count if isinstance(count, int) else len(f.steps)) - 1)
    ins = [s.input_tokens for s in run.steps if s.input_tokens]
    outs = [s.output_tokens for s in run.steps if s.output_tokens]
    return RunStats(
        steps=len(run.steps),
        tool_calls=len(run.tool_calls),
        tool_errors=sum(1 for s in run.tool_results if tool_error(s)),
        wasted_calls=wasted,
        input_tokens=sum(ins) if ins else None,
        output_tokens=sum(outs) if outs else None,
    )


def diagnose_run(run: Run) -> Diagnosis:
    findings = detect_all(run)
    stats = _stats(run, findings)

    if run.success is not None:
        failed, source = not run.success, "label"
    elif run.expected_output:
        failed, source = not answer_matches(run.expected_output, run.final_answer), "expected_output"
    else:
        failed, source = bool(findings), "detected"

    if not failed:
        notes = [f"Succeeded despite: {f.message}" for f in findings]
        return Diagnosis(run, "pass", None, "The run completed its task.", findings, stats, source, notes)

    if findings:
        top = findings[0]
        notes = [f.message for f in findings[1:]]
        return Diagnosis(run, "fail", top.cause, top.message, findings, stats, source, notes)

    if run.expected_output and not answer_matches(run.expected_output, run.final_answer):
        explanation = (
            f'Tools worked, but the answer ("{_short(run.final_answer or "")}") does not match the '
            f'expected output ("{_short(run.expected_output)}").'
        )
    else:
        explanation = "The run is marked as failed, and no tool or control-flow problem explains it."
    return Diagnosis(run, "fail", C.WRONG_ANSWER, explanation, findings, stats, source)


@dataclass
class FixItem:
    cause: Cause
    run_ids: list[str]

    @property
    def count(self) -> int:
        return len(self.run_ids)


@dataclass
class Report:
    diagnoses: list[Diagnosis]

    @property
    def total(self) -> int:
        return len(self.diagnoses)

    @property
    def passed(self) -> int:
        return sum(d.passed for d in self.diagnoses)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    @property
    def success_rate(self) -> float:
        return self.passed / self.total if self.total else 0.0

    @property
    def failures(self) -> list[Diagnosis]:
        return [d for d in self.diagnoses if not d.passed]

    @property
    def wasted_calls(self) -> int:
        return sum(d.stats.wasted_calls for d in self.diagnoses)

    @property
    def tool_calls(self) -> int:
        return sum(d.stats.tool_calls for d in self.diagnoses)

    def by_stage(self) -> dict[str, int]:
        counts = Counter(d.cause.stage for d in self.failures if d.cause)
        return {s: counts[s] for s in STAGES if counts[s]}

    def by_cause(self) -> dict[str, int]:
        return dict(Counter(d.cause.code for d in self.failures if d.cause).most_common())

    def fix_plan(self) -> list[FixItem]:
        groups: dict[str, FixItem] = {}
        for d in self.failures:
            assert d.cause is not None
            groups.setdefault(d.cause.code, FixItem(d.cause, [])).run_ids.append(d.run.id)
        order = {c: i for i, c in enumerate(C.PRIORITY)}
        return sorted(groups.values(), key=lambda i: (-i.count, order[i.cause.code]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": {
                "runs": self.total,
                "passed": self.passed,
                "failed": self.failed,
                "success_rate": round(self.success_rate, 4),
                "tool_calls": self.tool_calls,
                "wasted_calls": self.wasted_calls,
                "by_stage": self.by_stage(),
                "by_cause": self.by_cause(),
            },
            "fix_plan": [
                {
                    "cause": i.cause.code,
                    "title": i.cause.title,
                    "stage": i.cause.stage,
                    "count": i.count,
                    "runs": i.run_ids,
                    "fixes": list(i.cause.fixes),
                }
                for i in self.fix_plan()
            ],
            "runs": [d.to_dict() for d in self.diagnoses],
        }


def analyze(runs: Iterable[Run]) -> Report:
    """Diagnose every run and return a :class:`Report`."""
    return Report([diagnose_run(r) for r in runs])


def _short(text: str, width: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"
