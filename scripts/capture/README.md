# Real framework captures

These scripts run **real** LangGraph and OpenAI Agents SDK agents with a scripted model (no API key
needed) and save their output in every shape agentmortem reads. The results live in
`tests/fixtures/real/` and are checked by `tests/test_real_frameworks.py`.

```bash
pip install -e . langgraph langchain-core openai-agents \
  openinference-instrumentation-langchain openinference-instrumentation-openai-agents \
  opentelemetry-sdk opentelemetry-exporter-otlp-proto-common
cd scripts/capture
python langgraph_capture.py        # LangChain messages, OpenAI-format messages, OpenInference OTLP
python openai_agents_capture.py    # Responses API items, OpenInference OTLP
```

Captured with langgraph 1.3.2, openai-agents 0.27.0, openinference-instrumentation-langchain 0.1.93.

Note: the scripted model replaces the OpenAI client, so the Agents SDK trace has no LLM spans; with a
real model the SDK records them too.
