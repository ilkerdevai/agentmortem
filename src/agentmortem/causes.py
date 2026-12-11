"""Failure taxonomy for agent runs.

Grounded in what goes wrong in production tool-using agents, and aligned with
published taxonomies of LLM agent failures (e.g. MAST, Cemri et al., 2025):
specification and tool-use errors, control-flow failures, and verification gaps.
"""

from __future__ import annotations

from dataclasses import dataclass

STAGES = ("Infrastructure", "Context", "Tool calls", "Control flow", "Answer", "Unknown")


@dataclass(frozen=True)
class Cause:
    code: str
    title: str
    stage: str
    summary: str
    fixes: tuple[str, ...]


INFRA_ERROR = Cause(
    "infra_error",
    "Infrastructure error",
    "Infrastructure",
    "A rate limit, timeout or server error broke the run, not the agent's reasoning.",
    (
        "Retry transient errors (429, 5xx, timeouts) with exponential backoff inside the tool.",
        "Return a clear 'temporarily unavailable, retry later' message instead of a raw stack trace.",
        "Alert on infrastructure errors separately from agent-quality metrics.",
    ),
)

CONTEXT_OVERFLOW = Cause(
    "context_overflow",
    "Context window overflow",
    "Context",
    "The conversation outgrew the model's context window, or the output was cut off.",
    (
        "Truncate or summarise large tool outputs before adding them to the context.",
        "Paginate tools that can return many records; return IDs and fetch details on demand.",
        "Compact or summarise older turns once usage passes ~70% of the window.",
    ),
)

UNKNOWN_TOOL = Cause(
    "unknown_tool",
    "Called a tool that does not exist",
    "Tool calls",
    "The model invented a tool name that is not in its toolset.",
    (
        "Check the tool list sent to the model matches what the runtime can execute.",
        "Give tools distinct, descriptive names; avoid near-duplicates the model can blend.",
        "Return an error listing the valid tool names so the model can recover.",
    ),
)

INVALID_ARGUMENTS = Cause(
    "invalid_arguments",
    "Invalid tool arguments",
    "Tool calls",
    "The model called a tool with missing, unknown, mistyped or malformed arguments.",
    (
        "Tighten the parameter schema: required fields, enums, formats, and additionalProperties: false.",
        "Add a concrete example call to the tool description.",
        "Return validation errors that name the bad field and the expected value.",
    ),
)

REPEATED_FAILURE = Cause(
    "repeated_failure",
    "Retried a failing call unchanged",
    "Control flow",
    "The agent repeated the same failing call with the same arguments instead of adapting.",
    (
        "Make tool errors actionable: say what to change, not just that it failed.",
        "Detect identical retries in the runtime and inject a 'try a different approach' message.",
        "Cap retries per (tool, arguments) pair.",
    ),
)

TOOL_FAILURE = Cause(
    "tool_failure",
    "Tool failed and the agent could not recover",
    "Tool calls",
    "A tool call failed, nothing fixed it, and the run ended without completing the task.",
    (
        "Return error messages that say what went wrong and what to try instead; generic errors leave the model stuck.",
        "Check the failing tool directly: these runs may point at a real bug or a missing permission.",
        "Give the agent a fallback path (another tool, or asking the user) for this kind of failure.",
    ),
)

LOOP = Cause(
    "loop",
    "Stuck in a loop",
    "Control flow",
    "The agent kept repeating the same call or sequence of calls without making progress.",
    (
        "Add loop detection: stop or re-plan after the same call repeats 3 times.",
        "Make results state progress explicitly (e.g. 'page 2 of 5', 'no more results').",
        "Give the agent a 'finish' or 'give up' tool so ending is an explicit choice.",
    ),
)

STEP_LIMIT = Cause(
    "step_limit",
    "Ran out of steps",
    "Control flow",
    "The run ended at the step or recursion limit without a final answer.",
    (
        "Look at where the steps went: usually a loop or redundant lookups, not a limit that is too low.",
        "Ask the model to plan first, then execute, so it knows when it is done.",
        "Raise the limit only after removing wasted steps.",
    ),
)

IGNORED_ERROR = Cause(
    "ignored_error",
    "Ignored a tool error",
    "Answer",
    "A tool call failed and was never fixed, yet the agent answered as if it had succeeded.",
    (
        "Instruct the agent to report failed actions instead of continuing silently.",
        "Make error results unmistakable (a top-level 'error' field, not a buried message).",
        "Verify side effects (record exists, email sent) before the agent confirms success.",
    ),
)

HALLUCINATED_ACTION = Cause(
    "hallucinated_action",
    "Claimed an action it never took",
    "Answer",
    "The agent said it did something (booked, sent, updated) without calling any tool that does it.",
    (
        "Require a successful tool result before the agent may confirm an action.",
        "Use structured outputs that reference the tool call ID that performed the action.",
        "Lower temperature and state plainly that the agent cannot act without tools.",
    ),
)

UNGROUNDED_ANSWER = Cause(
    "ungrounded_answer",
    "Answer not supported by tool results",
    "Answer",
    "The final answer states facts (often numbers) that no tool returned.",
    (
        "Ask the agent to quote or cite tool results for every figure it reports.",
        "Add a grounding check on the final answer before it is returned.",
        "Return structured data from tools so values are copied, not recalled.",
    ),
)

GAVE_UP = Cause(
    "gave_up",
    "Gave up without trying",
    "Answer",
    "The agent declined the task without calling any of its available tools.",
    (
        "Describe in the system prompt which tasks each tool can handle.",
        "Improve tool descriptions so the model recognises they apply.",
        "Add few-shot examples of using tools for this kind of request.",
    ),
)

WRONG_ANSWER = Cause(
    "wrong_answer",
    "Wrong answer despite a clean run",
    "Answer",
    "Tools worked and nothing obviously broke, but the final answer does not match the expected output.",
    (
        "Read the trajectory: the agent may have queried the wrong entity or misread a result.",
        "Try a stronger model, or add a self-check step before answering.",
        "Add the case to your eval set so regressions are caught.",
    ),
)

ALL_CAUSES: tuple[Cause, ...] = (
    INFRA_ERROR,
    CONTEXT_OVERFLOW,
    UNKNOWN_TOOL,
    INVALID_ARGUMENTS,
    REPEATED_FAILURE,
    TOOL_FAILURE,
    LOOP,
    STEP_LIMIT,
    IGNORED_ERROR,
    HALLUCINATED_ACTION,
    UNGROUNDED_ANSWER,
    GAVE_UP,
    WRONG_ANSWER,
)

BY_CODE = {c.code: c for c in ALL_CAUSES}

PRIORITY = [c.code for c in ALL_CAUSES]
"""Root-cause precedence: earlier causes explain later symptoms (a loop explains a step limit)."""
