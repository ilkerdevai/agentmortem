"""Detectors: each scans a run for one failure pattern and reports evidence."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

from . import causes as C
from .causes import Cause
from .models import Run, Step
from .schema import validate
from .text import is_refusal, numbers

INFRA_RE = re.compile(
    r"rate.?limit|too many requests|\b429\b|\b50[234]\b|\b529\b|timed? ?out|timeout|service unavailable|"
    r"bad gateway|connection (?:reset|refused|error|aborted)|temporarily unavailable|overloaded|"
    r"\beconn\w+|\betimedout\b|\benotfound\b|socket hang up|internal server error|name or service not known|network is unreachable|"
    r"certificate_verify_failed|"
    r"bağlantı (?:reddedildi|hatası|kesildi)|zaman aşımı|çok fazla istek|hız sınırı aşıldı|sunucu hatası|"
    r"quota exceeded|insufficient_quota|exceeded your current quota",
    re.I,
)
CONTEXT_RE = re.compile(
    r"context.?length.?exceeded|maximum context length|context window|prompt is too long|too many tokens|"
    r"input is too long|exceeds? the (?:model'?s )?(?:maximum|max) (?:context|token)",
    re.I,
)
STEP_LIMIT_RE = re.compile(
    r"recursion limit|max(?:imum)?[ _](?:iterations|turns|steps)|(?:step|iteration|turn) limit|"
    r"agent stopped due to",
    re.I,
)
VALIDATION_RE = re.compile(
    r"missing (?:\d+ )?(?:required )?(?:positional )?(?:argument|parameter|field|property)|"
    r"required (?:argument|parameter|field|property)|field required|"
    r"invalid (?:argument|parameter|input|value|type|format)|validation error|"
    r"unexpected (?:keyword )?argument|got an unexpected|unknown (?:parameter|argument|field|property)|"
    r"is not of type|is not a valid",
    re.I,
)
UNKNOWN_TOOL_RE = re.compile(
    r"(?:unknown|invalid|no such|unsupported) (?:tool|function)|"
    r"(?:tool|function) ['\"`]?[\w.-]+['\"`]? (?:not found|does not exist|is not available|is not defined)",
    re.I,
)
ERROR_TEXT_RE = re.compile(
    r"^\s*(?:error|exception|traceback|failed|failure|fatal)\b|^\s*\w*(?:Error|Exception)\b|"
    r"\berror:\s|\bexception:\s|\bhttp\s*[45]\d\d\b|\bstatus(?:_code)?[\"'\s:=]+[45]\d\d\b|"
    r"^\s*an? (?:unexpected |internal )?error (?:occurred|happened)|error (?:occurred|happened) while|"
    r"^\s*[45]\d\d\s+(?:bad request|unauthorized|forbidden|not found|too many requests|"
    r"internal server error|bad gateway|service unavailable|gateway time-?out)\b|"
    r"^\s*rate limit(?:ed| exceeded)\b|"
    r"^\s*(?:connection (?:reset|refused|error|aborted)|(?:the )?request timed out|timeout (?:after|exceeded|error)|"
    r"could not connect|permission denied|no such file or directory)\b|"
    r"\bE(?:CONN\w+|TIMEDOUT|NOTFOUND)\b|\bstatus code [45]\d\d\b|: command not found\b|"
    r"^\s*(?:unauthori[sz]ed|forbidden|access denied|authentication failed|invalid api key|"
    r"internal server error|quota exceeded|out of memory)\b|"
    r"\binsufficient_quota\b|\byou exceeded your current quota\b|"
    r"^\s*(?:segmentation fault|operation not permitted|name or service not known|network is unreachable|"
    r"no space left on device|fetch failed|file not found)\b|"
    r"\bCERTIFICATE_VERIFY_FAILED\b|"
    r"^\s*(?:hata|istisna)\s*:|"
    r"^\s*(?:bağlantı (?:reddedildi|hatası|kesildi)|zaman aşımı|(?:istek )?zaman aşımına uğradı|"
    r"erişim reddedildi|yetkisiz erişim|izin reddedildi|dosya bulunamadı|"
    r"çok fazla istek|hız sınırı aşıldı|sunucu hatası)\b",
    re.I,
)
CLAIM_RE = re.compile(
    r"\b(?:i(?:'ve| have)|we(?:'ve| have)|has been|have been|is now|are now|was|were)\s+(?:\w+\s+){0,2}?"
    r"(?:booked|sent|created|updated|deleted|scheduled|cancell?ed|refunded|submitted|added|saved|completed|"
    r"processed|reset|changed|placed|ordered|paid|transferred|resolved|fixed|registered|published|uploaded|"
    r"emailed|notified|issued|applied|merged|deployed)\b|"
    r"\b(?:all set|successfully|is confirmed|has been confirmed|you(?:'re| are) all set)\b",
    re.I,
)
ACK_RE = re.compile(
    r"couldn'?t|could not|can'?t|cannot|unable|failed|wasn'?t able|were not able|did not succeed|"
    r"unfortunately|an error|error occurred|not possible|ran into|issue with|problem with|please try again|"
    r"(?:don'?t|do not|doesn'?t) have (?:access|the ability|permission)|not able to|no access",
    re.I,
)


@dataclass
class Finding:
    cause: Cause
    steps: list[int]
    message: str
    details: dict[str, object] = field(default_factory=dict)


def tool_error(step: Step) -> bool:
    """Did this tool result fail? Uses the trace's flag first, then the result's text."""
    if step.is_error is not None:
        return step.is_error
    return _text_is_error(step.content)


@lru_cache(maxsize=65536)
def _text_is_error(content: str) -> bool:
    text = content.strip()
    if not text:
        return False
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        data = None
    if isinstance(data, dict):
        if data.get("error") or data.get("errors"):
            return True
        if data.get("success") is False or data.get("ok") is False:
            return True
        return str(data.get("status", "")).lower() in ("error", "failed", "failure")
    return bool(ERROR_TEXT_RE.search(text[:400]))


def _calls_with_results(run: Run) -> list[tuple[int, str, str, Step | None]]:
    """(call step index, tool name, signature, result step) in call order."""
    results_by_id = {s.tool_call_id: s for s in run.steps if s.kind == "tool" and s.tool_call_id}
    unmatched: dict[str, list[Step]] = defaultdict(list)
    for s in run.steps:
        if s.kind == "tool" and not s.tool_call_id:
            unmatched[s.tool_name or ""].append(s)
    out = []
    for step, call in run.tool_calls:
        result = results_by_id.get(call.id) if call.id else None
        if result is None:
            # Fall back to the next result after this step for the same tool (or any tool).
            later = [
                s for s in run.steps if s.kind == "tool" and s.index > step.index and (s.tool_name in (None, call.name))
            ]
            result = later[0] if later else None
        out.append((step.index, call.name, call.signature(), result))
    return out


def detect_infra(run: Run) -> list[Finding]:
    findings = []
    for s in run.steps:
        failed = s.is_error or (s.kind == "tool" and tool_error(s))
        if failed and INFRA_RE.search(s.content[:2000]) and not CONTEXT_RE.search(s.content[:2000]):
            later_ok = (
                any(
                    t.kind == "tool" and t.tool_name == s.tool_name and t.index > s.index and not tool_error(t)
                    for t in run.steps
                )
                if s.kind == "tool"
                else False
            )
            if not later_ok:
                what = f"'{s.tool_name}'" if s.tool_name else "the model call"
                findings.append(
                    Finding(
                        C.INFRA_ERROR,
                        [s.index],
                        f"{what} failed with an infrastructure error at step {s.index}: {_snippet(s.content)}",
                    )
                )
    return findings[:1]


def detect_context(run: Run) -> list[Finding]:
    for s in run.steps:
        candidate = s.is_error or s.kind == "system" or (s.kind == "tool" and tool_error(s))
        if candidate and CONTEXT_RE.search(s.content[:2000]):
            return [
                Finding(C.CONTEXT_OVERFLOW, [s.index], f"Step {s.index} hit the context limit: {_snippet(s.content)}")
            ]
    last = next((s for s in reversed(run.steps) if s.kind == "assistant"), None)
    if last and (last.finish_reason or "").lower() in ("length", "max_tokens", "model_length"):
        return [
            Finding(
                C.CONTEXT_OVERFLOW,
                [last.index],
                f"The model's output at step {last.index} was cut off (finish reason '{last.finish_reason}').",
            )
        ]
    if run.context_window:
        for s in run.steps:
            if s.input_tokens and s.input_tokens >= 0.95 * run.context_window:
                return [
                    Finding(
                        C.CONTEXT_OVERFLOW,
                        [s.index],
                        f"Step {s.index} used {s.input_tokens:,} of {run.context_window:,} context tokens.",
                    )
                ]
    return []


def detect_unknown_tool(run: Run) -> list[Finding]:
    found = []
    if run.tools:
        for step, call in run.tool_calls:
            if call.name not in run.tools:
                close = _closest(call.name, list(run.tools))
                hint = f" (did it mean '{close}'?)" if close else ""
                found.append(
                    Finding(
                        C.UNKNOWN_TOOL,
                        [step.index],
                        f"Step {step.index} calls '{call.name}', which is not one of the "
                        f"{len(run.tools)} available tools{hint}.",
                        {"tool": call.name},
                    )
                )
    if not found:
        for s in run.tool_results:
            if (tool_error(s) or len(s.content) < 300) and UNKNOWN_TOOL_RE.search(s.content[:2000]):
                found.append(
                    Finding(C.UNKNOWN_TOOL, [s.index], f"Step {s.index} reports an unknown tool: {_snippet(s.content)}")
                )
    return found[:1]


def detect_invalid_arguments(run: Run) -> list[Finding]:
    for step, call in run.tool_calls:
        if not call.arguments_valid_json:
            return [
                Finding(
                    C.INVALID_ARGUMENTS,
                    [step.index],
                    f"Step {step.index} calls '{call.name}' with arguments that are not valid JSON: "
                    f"{_snippet(call.raw_arguments or '')}",
                )
            ]
        schema = (run.tools or {}).get(call.name)
        if schema:
            problems = validate(call.arguments, schema)
            if problems:
                return [
                    Finding(
                        C.INVALID_ARGUMENTS,
                        [step.index],
                        f"Step {step.index} calls '{call.name}' with invalid arguments: {'; '.join(problems[:3])}.",
                        {"tool": call.name, "problems": problems},
                    )
                ]
    for s in run.tool_results:
        if tool_error(s) and VALIDATION_RE.search(s.content[:2000]):
            return [
                Finding(
                    C.INVALID_ARGUMENTS,
                    [s.index],
                    f"'{s.tool_name or 'A tool'}' rejected its arguments at step {s.index}: {_snippet(s.content)}",
                )
            ]
    return []


def detect_repeated_failure(run: Run) -> list[Finding]:
    failures: dict[str, list[int]] = defaultdict(list)
    for idx, _name, sig, result in _calls_with_results(run):
        if result is not None and tool_error(result):
            failures[sig].append(idx)
    for sig, steps in failures.items():
        if len(steps) >= 2:
            return [
                Finding(
                    C.REPEATED_FAILURE,
                    steps,
                    f"The same failing call {_snippet(sig, 80)} was made {len(steps)} times (steps {_list(steps)}).",
                    {"signature": sig, "count": len(steps)},
                )
            ]
    return []


def detect_tool_failure(run: Run) -> list[Finding]:
    """A tool error that nothing fixed, in a run that ended by admitting failure or without an answer."""
    answer = run.final_answer
    gave_in = answer is None or is_refusal(answer) or bool(ACK_RE.search(answer))
    if not gave_in:
        return []
    for s in run.tool_results:
        if tool_error(s):
            fixed = any(
                t.kind == "tool" and t.index > s.index and t.tool_name == s.tool_name and not tool_error(t)
                for t in run.steps
            )
            if not fixed:
                return [
                    Finding(
                        C.TOOL_FAILURE,
                        [s.index],
                        f"'{s.tool_name or 'A tool'}' failed at step {s.index} ({_snippet(s.content, 80)}) and the "
                        f"agent could not recover.",
                    )
                ]
    return []


def detect_loop(run: Run) -> list[Finding]:
    calls = [(idx, sig) for idx, _n, sig, _r in _calls_with_results(run)]
    sigs = [s for _, s in calls]
    for period in (2, 3):  # repeating sequences are more informative than single repeated calls
        for i in range(len(sigs) - 3 * period + 1):
            block = sigs[i : i + period]
            if (
                len(set(block)) == period
                and sigs[i + period : i + 2 * period] == block
                and sigs[i + 2 * period : i + 3 * period] == block
            ):
                steps = [calls[j][0] for j in range(i, i + 3 * period)]
                names = " → ".join(b.split("(")[0] for b in block)
                return [
                    Finding(
                        C.LOOP,
                        steps,
                        f"The sequence {names} repeated 3 times (steps {_list(steps)}).",
                        {"cycle": block, "count": 3 * period},
                    )
                ]
    counts = Counter(sigs)
    sig, n = counts.most_common(1)[0] if counts else ("", 0)
    if n >= 3:
        steps = [i for i, s in calls if s == sig]
        return [
            Finding(
                C.LOOP,
                steps,
                f"The call {_snippet(sig, 80)} was repeated {n} times (steps {_list(steps)}).",
                {"signature": sig, "count": n},
            )
        ]
    return []


def detect_step_limit(run: Run) -> list[Finding]:
    for s in run.steps:
        candidate = (
            s.is_error
            or s.kind == "system"
            or (s.kind == "tool" and (tool_error(s) or len(s.content) < 300))
            or (s.kind == "assistant" and len(s.content) < 300)
        )
        if candidate and STEP_LIMIT_RE.search(s.content[:2000]):
            return [
                Finding(C.STEP_LIMIT, [s.index], f"The run hit its step limit at step {s.index}: {_snippet(s.content)}")
            ]
    turns = sum(1 for s in run.steps if s.kind == "assistant")
    if run.max_steps and turns >= run.max_steps and run.final_answer is None:
        return [
            Finding(
                C.STEP_LIMIT, [run.steps[-1].index], f"The run used all {run.max_steps} steps without a final answer."
            )
        ]
    if run.steps and run.final_answer is None and any(s.kind == "assistant" for s in run.steps):
        last = run.steps[-1]
        return [
            Finding(
                C.STEP_LIMIT,
                [last.index],
                f"The run stopped at step {last.index} in the middle of tool use, without a final answer.",
            )
        ]
    return []


def detect_ignored_error(run: Run) -> list[Finding]:
    answer = run.final_answer
    if not answer or is_refusal(answer) or ACK_RE.search(answer):
        return []
    for s in run.tool_results:
        if tool_error(s):
            fixed = any(
                t.kind == "tool" and t.index > s.index and t.tool_name == s.tool_name and not tool_error(t)
                for t in run.steps
            )
            if not fixed:
                return [
                    Finding(
                        C.IGNORED_ERROR,
                        [s.index, run.steps[-1].index],
                        f"'{s.tool_name or 'A tool'}' failed at step {s.index} ({_snippet(s.content, 70)}) and "
                        f"was never retried successfully, but the final answer does not mention it.",
                    )
                ]
    return []


def detect_hallucinated_action(run: Run) -> list[Finding]:
    answer = run.final_answer
    claim = CLAIM_RE.search(answer) if answer else None
    if not answer or claim is None or ACK_RE.search(answer):
        return []
    ok_results = [s for s in run.tool_results if not tool_error(s)]
    if not run.tool_calls:
        return [
            Finding(
                C.HALLUCINATED_ACTION,
                [run.steps[-1].index],
                f'The final answer claims an action ("{_snippet(claim.group(0), 40)}") '
                f"but the agent never called a tool.",
            )
        ]
    if not ok_results and not any(tool_error(s) for s in run.tool_results):
        return [
            Finding(
                C.HALLUCINATED_ACTION,
                [run.steps[-1].index],
                "The final answer claims an action, but no tool call returned a result.",
            )
        ]
    return []


def detect_ungrounded(run: Run) -> list[Finding]:
    answer = run.final_answer
    if not answer or not run.tool_results:
        return []
    sources = " ".join(s.content for s in run.steps if s.kind in ("tool", "user", "system"))
    sources += " " + " ".join(json.dumps(c.arguments) for _, c in run.tool_calls if c.arguments is not None)
    available = numbers(sources)
    stated = [n for n in sorted(numbers(answer)) if n not in available and (("." in n) or int(n) > 10)]
    if stated:
        return [
            Finding(
                C.UNGROUNDED_ANSWER,
                [run.steps[-1].index],
                f"The final answer states {', '.join(stated[:4])}, which no tool returned.",
                {"unsupported": stated},
            )
        ]
    return []


def detect_gave_up(run: Run) -> list[Finding]:
    answer = run.final_answer
    if answer and run.tools and not run.tool_calls and (is_refusal(answer) or ACK_RE.search(answer)):
        return [
            Finding(
                C.GAVE_UP,
                [run.steps[-1].index],
                f'The agent declined ("{_snippet(answer, 60)}") without trying any of its {len(run.tools)} tools.',
            )
        ]
    return []


DETECTORS = (
    detect_infra,
    detect_context,
    detect_unknown_tool,
    detect_invalid_arguments,
    detect_repeated_failure,
    detect_tool_failure,
    detect_loop,
    detect_step_limit,
    detect_ignored_error,
    detect_hallucinated_action,
    detect_ungrounded,
    detect_gave_up,
)


def detect_all(run: Run) -> list[Finding]:
    findings: list[Finding] = []
    for detector in DETECTORS:
        findings.extend(detector(run))
    repeated = {f.details.get("signature") for f in findings if f.cause.code == "repeated_failure"}
    findings = [f for f in findings if not (f.cause.code == "loop" and f.details.get("signature") in repeated)]
    order = {code: i for i, code in enumerate(C.PRIORITY)}
    return sorted(findings, key=lambda f: order[f.cause.code])


def _snippet(text: str, width: int = 100) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _list(items: list[int]) -> str:
    return ", ".join(str(i) for i in items[:8]) + ("…" if len(items) > 8 else "")


def _closest(name: str, options: list[str]) -> str | None:
    import difflib

    match = difflib.get_close_matches(name, options, n=1, cutoff=0.6)
    return match[0] if match else None
