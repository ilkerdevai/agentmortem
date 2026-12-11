"""Run a real OpenAI Agents SDK agent with a scripted model and save its items and trace."""

import asyncio
import json
from pathlib import Path

from agents import Agent, RunConfig, Runner, function_tool
from agents.items import ModelResponse
from agents.models.interface import Model, ModelProvider
from agents.usage import Usage
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText
from openinference.instrumentation.openai_agents import OpenAIAgentsInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from otlp_util import spans_to_otlp_json

from agentmortem import RunRecorder

OUT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "real"

exporter = InMemorySpanExporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(exporter))
OpenAIAgentsInstrumentor().instrument(tracer_provider=provider)


@function_tool
def issue_refund(order_id: str, amount: float) -> str:
    """Refund an order."""
    return json.dumps({"refund_id": "RF-1", "amount": amount})


@function_tool
def get_order(order_id: str) -> str:
    """Look up an order."""
    return json.dumps({"order_id": order_id, "total": 89.9})


def call(name, arguments, i):
    return ResponseFunctionToolCall(
        type="function_call", call_id=f"c{i}", name=name, arguments=arguments, id=f"fc{i}", status="completed"
    )


def say(text):
    return ResponseOutputMessage(
        type="message",
        id="m",
        role="assistant",
        status="completed",
        content=[ResponseOutputText(type="output_text", text=text, annotations=[])],
    )


class ScriptedModel(Model):
    def __init__(self, script):
        self.script = list(script)

    async def get_response(self, *args, **kwargs):
        return ModelResponse(output=[self.script.pop(0)], usage=Usage(), response_id=None)

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError


class ScriptedProvider(ModelProvider):
    def __init__(self, script):
        self.model = ScriptedModel(script)

    def get_model(self, model_name):
        return self.model


SCENARIOS = {
    "oa-badargs": (
        "Refund half of A-6001",
        [
            call("issue_refund", '{"order": "A-6001", "amount": "half"}', 1),
            say("Unfortunately I couldn't process the refund."),
        ],
    ),
    "oa-ungrounded": (
        "How much was A-1042?",
        [call("get_order", '{"order_id": "A-1042"}', 2), say("Order A-1042 cost $129.50.")],
    ),
    "oa-ok": (
        "How much was A-1042?",
        [call("get_order", '{"order_id": "A-1042"}', 3), say("Order A-1042 cost $89.90.")],
    ),
}


async def main():
    recorder = RunRecorder(OUT / "openai_agents_items.jsonl", append=False)
    for run_id, (task, script) in SCENARIOS.items():
        agent = Agent(name="support", instructions="Help customers.", tools=[issue_refund, get_order])
        result = await Runner.run(agent, task, run_config=RunConfig(model_provider=ScriptedProvider(script)))
        recorder.record(messages=result.to_input_list(), id=run_id)


asyncio.run(main())
spans = exporter.get_finished_spans()
(OUT / "openai_agents_openinference_otlp.json").write_text(json.dumps(spans_to_otlp_json(spans)))
print(f"saved {len(SCENARIOS)} runs and {len(spans)} spans to {OUT}")
