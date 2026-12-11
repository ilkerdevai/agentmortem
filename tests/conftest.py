from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "src" / "agentmortem" / "demo"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def demo_runs() -> Path:
    return DEMO / "runs.jsonl"


@pytest.fixture
def demo_tools() -> Path:
    return DEMO / "tools.json"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES
