"""Offline tests: a scripted (replay) model client replaces Groq, so the group chat
flow, termination conditions, code execution and logging can be checked with no
API key. Run: python -m pytest -q tests"""
import asyncio
import sys
from pathlib import Path

import pytest
from autogen_ext.models.replay import ReplayChatCompletionClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import quality_team as qt  # noqa: E402

CODE_V1 = '''```python
import pandas as pd
df = pd.read_csv("data/shaft_diameters.csv")
x = df[df.machine_id == "M1"]["diameter_mm"]
print("M1 mean:", round(x.mean(), 4))
```'''
CODE_V2 = '''```python
import pandas as pd
df = pd.read_csv("data/shaft_diameters.csv")
x = df[df.machine_id == "M1"]["diameter_mm"]
print("M1 mean:", round(x.mean(), 4))
print("M1 std:", round(x.std(), 4))
```'''


@pytest.fixture
def work_dir(tmp_path):
    return qt.prepare_workspace(tmp_path / "ws")


def run(client, task, work_dir, max_messages=14):
    return asyncio.run(qt.run_task(client, "t", task, work_dir, max_messages=max_messages, show=False))


def test_route_follows_workflow():
    from autogen_agentchat.messages import TextMessage
    m = lambda s: TextMessage(source=s, content="x")
    assert qt.route([m("user")]) == "Analyst"
    assert qt.route([m("user"), m("Analyst")]) == "Developer"
    assert qt.route([m("Developer")]) == "Executor"
    assert qt.route([m("Executor")]) == "Evaluator"
    assert qt.route([m("Evaluator")]) == "Developer"


def test_feedback_loop_then_approval(work_dir):
    client = ReplayChatCompletionClient([
        "READY\n1. Load data/shaft_diameters.csv. 2. Mean and std for M1.",   # Analyst
        CODE_V1,                                                                 # Developer
        "The standard deviation is missing, so this is not APPROVED yet. Please add it.",  # Evaluator (feedback)
        CODE_V2,                                                                 # Developer (refined)
        "Verdict: done.\n| stat | value |\n|---|---|\n| mean | ok |\nAPPROVED",  # Evaluator
    ])
    rec = run(client, "Mean and standard deviation for M1", work_dir)
    sources = [s for s, _ in rec.messages]
    assert sources == ["user", "Analyst", "Developer", "Executor", "Evaluator", "Developer", "Executor", "Evaluator"]
    assert rec.status == "approved"
    executed = [t for s, t in rec.messages if s == "Executor"]
    assert "M1 mean: 24.9999" in executed[0] and "M1 std:" in executed[1]   # real execution, real numbers
    assert "APPROVED" not in rec.final_response


def test_need_input_stops_after_analyst(work_dir):
    client = ReplayChatCompletionClient(["MISSING INPUT\nMachine M9 does not exist and no spec limits were given."])
    rec = run(client, "Cpk for M9", work_dir)
    assert rec.status == "needs_input" and len(rec.messages) == 2
    assert rec.final_response.startswith("More information is needed")


def test_message_limit_gives_fallback_response(work_dir):
    client = ReplayChatCompletionClient(["READY\nplan", CODE_V1, "Not good enough, add std."] * 3)
    rec = run(client, "Mean for M1", work_dir, max_messages=5)
    assert rec.status == "stopped_at_limit"
    assert "message limit" in rec.final_response and "Last executed output" in rec.final_response


def test_code_error_is_returned_to_the_chat(work_dir):
    client = ReplayChatCompletionClient([
        "READY\nplan", "```python\nimport pandas as pd\npd.read_csv('data/missing.csv')\n```",
        "The code failed: file not found.", CODE_V1, "Fine.\nAPPROVED"])
    rec = run(client, "Mean for M1", work_dir)
    first_exec = [t for s, t in rec.messages if s == "Executor"][0]
    assert "FileNotFoundError" in first_exec and rec.status == "approved"


def test_empty_task_rejected(work_dir):
    rec = run(ReplayChatCompletionClient([]), "   ", work_dir)
    assert rec.status == "error" and "Empty task" in rec.final_response


def test_save_log_writes_markdown(work_dir, tmp_path):
    client = ReplayChatCompletionClient(["MISSING INPUT: no spec limits."])
    rec = run(client, "Cpk please", work_dir)
    path = qt.save_log(rec, tmp_path / "logs")
    text = path.read_text()
    assert "## Conversation" in text and "### [2] Analyst" in text


def test_unsafe_code_is_blocked(work_dir):
    client = ReplayChatCompletionClient([
        "plan", "```python\nimport os\nos.system('ls')\n```", "Unsafe code was blocked; rewrite with pandas.",
        CODE_V1, "Fine.\nAPPROVED"])
    rec = run(client, "Mean for M1", work_dir)
    first_exec = [t for s, t in rec.messages if s == "Executor"][0]
    assert "Blocked for safety" in first_exec and rec.status == "approved"


def test_plan_mentioning_keyword_does_not_stop(work_dir):
    """Run 1 bug: a valid plan that mentioned the stop keyword ended the chat."""
    client = ReplayChatCompletionClient([
        "READY\n1. Compute the mean. (No MISSING INPUT here.)", CODE_V1, "Fine.\nAPPROVED"])
    rec = run(client, "Mean for M1", work_dir)
    assert rec.status == "approved" and len(rec.messages) == 5
