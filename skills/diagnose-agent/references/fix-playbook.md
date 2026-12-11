# Fix playbook

Confirm the diagnosis on real runs first, change one thing at a time, and re-run the same scenarios.

## Infrastructure error
- Retry 429/5xx/timeouts inside the tool with exponential backoff and jitter; the model should not see transient errors.
- When retries are exhausted, return a short, clear message ("orders service unavailable, try later").
- Track infrastructure failures separately so they do not distort agent-quality metrics.

## Context window overflow
- Cap tool output size; summarise or paginate large results and return IDs instead of full records.
- Drop or summarise old turns once context use passes ~70%.
- For truncated answers (finish reason `length`), raise the output token limit or ask for shorter output.

## Called a tool that does not exist
- Make sure the tool list sent to the model matches what the runtime executes (stale prompts are common).
- Avoid near-duplicate names; return an error listing valid tool names.

## Invalid tool arguments
- Tighten the schema: `required`, `enum`, `format`, `additionalProperties: false`, clear field descriptions.
- Put one realistic example call in the tool description.
- Return validation errors that name the field and the expected value, so the model can correct itself.
- Turn on strict / structured tool calling where the provider supports it.

## Retried a failing call unchanged
- Error messages should say what to change ("add city and ZIP code"), not only that it failed.
- Detect identical (tool, arguments) retries in the agent loop and inject a nudge or stop after 2.

## Stuck in a loop
- Add a loop guard: same call 3 times, or a repeating sequence, triggers re-planning or a stop.
- Make tool results show progress (`page 2 of 5`, `has_more: false`).
- Offer an explicit `finish` / `give_up` tool.

## Ran out of steps
- Usually a symptom: look for loops, redundant lookups, or missing information first.
- Plan-then-act prompting helps the agent know when it is done. Raise the limit last.

## Ignored a tool error
- Instruct the agent to report failed actions and never confirm success after an error.
- Make failures unmistakable: a top-level `"error"` field or `is_error: true`.
- Verify side effects in code before the agent confirms them.

## Claimed an action it never took
- Allow confirmations only when a successful tool result exists in the same turn.
- Structured final outputs that reference the tool call ID make this checkable.

## Answer not supported by tool results
- Ask the agent to copy figures from tool results and cite them.
- Add a grounding check on the final answer (numbers must appear in tool outputs).

## Gave up without trying
- State in the system prompt what each tool is for and that the agent must try them before declining.
- Improve tool descriptions so the model recognises they apply; add a few-shot example.

## Wrong answer despite a clean run
- Read the trajectory: wrong entity, misread result, or missing comparison logic.
- Try a stronger model or a self-check step; add the case to the eval set.
