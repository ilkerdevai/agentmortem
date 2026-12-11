"""Record runs from a hand-written OpenAI tool-calling loop, then run a post-mortem.

Set OPENAI_API_KEY, then: python examples/openai_agent_loop.py
"""

import json

from openai import OpenAI

from agentmortem import RunRecorder, analyze, load_runs

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Current weather for a city.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
                "additionalProperties": False,
            },
        },
    }
]


def get_weather(city: str) -> str:
    return json.dumps({"city": city, "temp_c": 18, "conditions": "cloudy"})


def run_agent(client: OpenAI, task: str, max_steps: int = 6) -> list:
    messages = [{"role": "user", "content": task}]
    for _ in range(max_steps):
        reply = client.chat.completions.create(model="gpt-4.1-mini", messages=messages, tools=TOOLS)
        msg = reply.choices[0].message
        messages.append(msg.model_dump(exclude_none=True))
        if not msg.tool_calls:
            break
        for call in msg.tool_calls:
            try:
                result = get_weather(**json.loads(call.function.arguments))
            except Exception as exc:  # report tool errors to the model, as real agents do
                result = f"Error: {exc}"
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return messages


if __name__ == "__main__":
    client = OpenAI()
    recorder = RunRecorder("runs.jsonl", append=False)
    for i, task in enumerate(["What's the weather in Lisbon?", "Is it raining in Oslo and Bergen?"]):
        recorder.record(messages=run_agent(client, task), tools=TOOLS, id=f"run-{i + 1}")

    report = analyze(load_runs("runs.jsonl"))
    print(f"{report.passed}/{report.total} runs succeeded")
    for d in report.failures:
        print(d.run.id, d.cause.title, "-", d.explanation)
