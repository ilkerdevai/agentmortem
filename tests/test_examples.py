"""The README's Python API snippet and the bundled example must keep working."""

import re
import runpy
from importlib import resources
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_python_api_snippet_runs_against_the_demo(capsys):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", readme, re.S)
    snippet = next(b for b in blocks if "analyze(load_runs(" in b)
    demo = resources.files("agentmortem") / "demo"
    snippet = snippet.replace("runs.jsonl", (demo / "runs.jsonl").as_posix()).replace(
        "tools.json", (demo / "tools.json").as_posix()
    )
    exec(compile(snippet, "README.md", "exec"), {})
    out = capsys.readouterr().out
    assert "runs succeeded" in out
    assert "infra_error" in out


def test_python_api_example_runs(capsys):
    runpy.run_path(str(ROOT / "examples" / "python_api.py"), run_name="__main__")
    out = capsys.readouterr().out
    assert "2/14 runs succeeded" in out
    assert "Failures by stage" in out
