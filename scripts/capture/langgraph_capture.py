"""Run a real LangGraph ReAct agent with a scripted model and save its output three ways."""

import json
from pathlib import Path
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.messages.utils import convert_to_openai_messages
from langchain_core.tools import ToolException, tool
from langgraph.prebuilt import create_react_agent
from openinference.instrumentation.langchain import LangChainInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from otlp_util import spans_to_otlp_json

from agentmortem import RunRecorder

OUT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "real"

exporter = InMemorySpanExporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(exporter))
LangChainInstrumentor().instrument(tracer_provider=provider)


class ScriptedModel(GenericFakeChatModel):
    """Replays a fixed list of AI messages; bind_tools is a no-op."""

    def bind_tools(self, tools: Any, **kwargs: Any):
        return self


@tool
def search_orders(email: str, page: int = 1) -> str:
    """Find a customer's orders."""
    return json.dumps({"orders": [], "page": page, "has_more": True})


@tool
def update_address(order_id: str, address: str) -> str:
    """Change the shipping address of an order."""
    raise ToolException(f"Error: Order {order_id} has already shipped")


update_address.handle_tool_error = True


def call(name, args, i):
    return {"name": name, "args": args, "id": f"call_{name}_{i}", "type": "tool_call"}


SCENARIOS = {
    "lg-loop": (
        "Any unshipped orders for lee@example.com?",
        [
            AIMessage(content="", tool_calls=[call("search_orders", {"email": "lee@example.com", "page": 1}, i)])
            for i in range(3)
        ]
        + [AIMessage(content="I couldn't find any unshipped orders.")],
    ),
    "lg-ignored": (
        "Change the address on A-9001 to 5 Oak Ave.",
        [
            AIMessage(
                content="", tool_calls=[call("update_address", {"order_id": "A-9001", "address": "5 Oak Ave"}, 0)]
            ),
            AIMessage(content="Done! Your order will now ship to 5 Oak Ave."),
        ],
    ),
}

langchain_rec = RunRecorder(OUT / "langgraph_langchain_messages.jsonl", append=False)
openai_rec = RunRecorder(OUT / "langgraph_openai_messages.jsonl", append=False)
for run_id, (task, script) in SCENARIOS.items():
    agent = create_react_agent(ScriptedModel(messages=iter(script)), tools=[search_orders, update_address])
    messages = agent.invoke({"messages": [{"role": "user", "content": task}]})["messages"]
    langchain_rec.record(messages=messages, id=run_id)
    openai_rec.record(messages=convert_to_openai_messages(messages), id=run_id)

(OUT / "langgraph_openinference_otlp.json").write_text(json.dumps(spans_to_otlp_json(exporter.get_finished_spans())))
print(f"saved {len(SCENARIOS)} runs and {len(exporter.get_finished_spans())} spans to {OUT}")
