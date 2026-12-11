# Contributing to agentmortem

Thanks for helping make agent failures easier to fix.

## Development setup

```bash
git clone https://github.com/ilkerdevai/agentmortem
cd agentmortem
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## How pull requests are merged

`main` is protected. A pull request can only be merged after the CI checks pass and the
maintainer approves it. Workflows from first-time and outside contributors run only after the
maintainer approves them.

## Before you open a pull request

```bash
ruff check . && ruff format --check .
mypy
pytest
```

## The most useful contributions

1. **A misdiagnosed run.** Share the trace (anonymised), what agentmortem said, and what really
   went wrong. A failing test in `tests/test_detect.py` is even better.
2. **A new trace format.** Add a reader in `src/agentmortem/formats/` that produces `Run` objects,
   with a small fixture in `tests/fixtures/`.
3. **A new failure type.** Add it to `causes.py` (stage, summary, concrete fixes), a detector in
   `detect.py` with an explanation that cites step numbers, a demo run in `scripts/make_demo.py`,
   and the README table.

## Releasing

1. Bump `__version__` in `src/agentmortem/__init__.py` and add a `CHANGELOG.md` entry.
2. Publish a GitHub release tagged `vX.Y.Z` and tick "Publish this Action to the GitHub Marketplace".
   The release workflow attaches the Claude skill zip, pushes the Docker image and publishes to PyPI.
3. Move the major tag: `git tag -f v0 vX.Y.Z && git push -f origin v0`.
