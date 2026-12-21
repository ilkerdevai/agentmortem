import io
import json
import sys
from pathlib import Path

from agentmortem.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_demo(capsys):
    assert main(["demo", "--show", "all"]) == 0
    out = capsys.readouterr().out
    assert "success rate 14%" in out and "Claimed an action it never took" in out


def test_formats_and_saves(tmp_path, demo_runs, demo_tools, capsys):
    assert main(["run", str(demo_runs), "-t", str(demo_tools), "-f", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["failed"] == 12
    paths = {k: tmp_path / f"r.{k}" for k in ("json", "md", "html")}
    assert (
        main(
            [
                "run",
                str(demo_runs),
                "--show",
                "none",
                "--save-json",
                str(paths["json"]),
                "--save-markdown",
                str(paths["md"]),
                "--save-html",
                str(paths["html"]),
            ]
        )
        == 0
    )
    assert paths["md"].read_text(encoding="utf-8").startswith("# Agent post-mortem")
    assert "<!DOCTYPE html>" in paths["html"].read_text(encoding="utf-8")
    out = tmp_path / "t.txt"
    assert main(["run", str(demo_runs), "-o", str(out)]) == 0 and "agentmortem" in out.read_text(encoding="utf-8")


def test_fail_under(demo_runs):
    assert main(["run", str(demo_runs), "--show", "none", "--fail-under", "0.5"]) == 1
    assert main(["run", str(demo_runs), "--show", "none", "--fail-under", "0.1"]) == 0


def test_errors_and_help(tmp_path, capsys):
    assert main(["run", str(tmp_path / "missing.jsonl")]) == 2
    assert "not found" in capsys.readouterr().err
    assert main(["causes"]) == 0 and "Stuck in a loop" in capsys.readouterr().out
    assert main([]) == 0


def test_legacy_code_page_output(monkeypatch):
    raw = io.BytesIO()
    legacy = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", legacy)
    assert main(["demo", "--show", "none"]) == 0
    legacy.flush()
    assert "█".encode() in raw.getvalue()


def test_html_escapes_untrusted_content():
    from agentmortem import analyze, runs_from_data
    from agentmortem.render import render_html, render_markdown

    r = runs_from_data(
        [
            {
                "messages": [
                    {"role": "user", "content": "<script>x</script> | pipe"},
                    {"role": "assistant", "content": "I've sent <b>it</b>."},
                ]
            }
        ]
    )
    report = analyze(r)
    html = render_html(report)
    assert "<script>x</script>" not in html and "&lt;script&gt;" in html
    assert "\\| pipe" in render_markdown(report)


def test_all_passing_report():
    from agentmortem import analyze, runs_from_data
    from agentmortem.render import render_markdown

    report = analyze(
        runs_from_data([{"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]}])
    )
    assert "Every run succeeded" in render_markdown(report)


def test_empty_input_does_not_claim_every_run_succeeded(tmp_path, capsys):
    from agentmortem.render import render_markdown

    empty = tmp_path / "empty.jsonl"
    empty.write_text("")
    assert main(["run", str(empty)]) == 0
    out = capsys.readouterr().out
    assert "No runs found" in out
    assert "Every run succeeded" not in out

    from agentmortem import analyze

    md = render_markdown(analyze([]))
    assert "No runs found" in md
    assert "Every run succeeded" not in md


def test_empty_input_still_fails_the_ci_gate(tmp_path):
    empty = tmp_path / "empty.jsonl"
    empty.write_text("")
    assert main(["run", str(empty), "--fail-under", "0.9"]) == 1


def test_runs_can_be_piped_through_stdin(monkeypatch, demo_runs, capsys):
    data = demo_runs.read_bytes()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8"))
    assert main(["run", "-", "-f", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["runs"] == 14


def test_stdin_errors_name_stdin_not_a_file(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"{bad json"), encoding="utf-8"))
    assert main(["run", "-"]) == 2
    assert "<stdin>" in capsys.readouterr().err


def test_metadata_files():
    import yaml

    meta = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    assert meta["name"] == "agentmortem" and len(meta["description"]) < 125
    assert meta["branding"]["icon"] and meta["runs"]["using"] == "composite"
    for skill in (ROOT / "skills").iterdir():
        _, front, _ = (skill / "SKILL.md").read_text(encoding="utf-8").split("---", 2)
        fields = dict(line.split(": ", 1) for line in front.strip().splitlines())
        assert set(fields) <= {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
        assert fields["name"] == skill.name and len(fields["description"]) <= 200
