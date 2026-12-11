"""Analyse the built-in demo from Python: `python examples/python_api.py`."""

from importlib import resources

from agentmortem import analyze, load_runs, load_tools

demo = resources.files("agentmortem") / "demo"
report = analyze(load_runs(str(demo / "runs.jsonl"), tools=load_tools(str(demo / "tools.json"))))

print(f"{report.passed}/{report.total} runs succeeded ({report.success_rate:.0%})")
print("Failures by stage:", report.by_stage())
print(f"Tool calls wasted on loops and retries: {report.wasted_calls}")
print()
for item in report.fix_plan():
    print(f"[{item.cause.stage}] {item.cause.title}: {', '.join(item.run_ids)}")
    print(f"    fix: {item.cause.fixes[0]}")
