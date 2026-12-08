"""
QualityLens investigation team: an AutoGen multi-agent group chat.

Flow (custom speaker selection):
    user task -> Analyst -> Developer -> Executor -> Evaluator
                               ^                        |
                               +---- feedback ----------+   (until APPROVED)

Termination: the Evaluator's final report ends with APPROVED, the Analyst's reply
starts with MISSING INPUT, or the message limit is reached.

LLM: Groq's free OpenAI-compatible API through AutoGen's OpenAIChatCompletionClient.
"""
import asyncio
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from autogen_agentchat.agents import ApprovalRequest, ApprovalResponse, AssistantAgent, CodeExecutorAgent
from autogen_agentchat.base import TaskResult
from autogen_agentchat.conditions import FunctionalTermination, MaxMessageTermination
from autogen_agentchat.messages import BaseChatMessage
from autogen_agentchat.teams import SelectorGroupChat
from autogen_core.models import ModelInfo
from autogen_ext.code_executors.local import LocalCommandLineCodeExecutor
from autogen_ext.models.openai import OpenAIChatCompletionClient

from agents.personas import ANALYST, DEVELOPER, EVALUATOR, EXECUTOR

HERE = Path(__file__).resolve().parent
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
PREFERRED_MODELS = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b", "qwen/qwen3-32b"]
DEFAULT_MAX_MESSAGES = 14


# ---------------------------------------------------------------------------
# 1. Credentials and model client
# ---------------------------------------------------------------------------
def load_key(name="GROQ_API_KEY"):
    """Read the Groq key from Colab Secrets or an environment variable. Never printed."""
    key = None
    try:
        from google.colab import userdata
        key = userdata.get(name)
    except Exception:
        pass
    key = key or os.getenv(name)
    if not key:
        raise RuntimeError(f"No API key: add a Colab secret or environment variable called {name}.")
    return key


def pick_model(api_key):
    """Choose the first preferred model that this Groq key can use."""
    from openai import OpenAI
    available = {m.id for m in OpenAI(api_key=api_key, base_url=GROQ_BASE_URL).models.list().data}
    for m in PREFERRED_MODELS:
        if m in available:
            return m
    raise RuntimeError(f"None of {PREFERRED_MODELS} is available. Available: {sorted(available)}")


def make_model_client(api_key, model):
    """AutoGen model client for Groq. model_info is required for non-OpenAI models.

    max_retries lets the OpenAI SDK wait and retry on rate limits (HTTP 429),
    which the free tier hits often in multi-agent chats.
    max_tokens is high because reasoning models spend hidden tokens before answering.
    """
    return OpenAIChatCompletionClient(
        model=model,
        api_key=api_key,
        base_url=GROQ_BASE_URL,
        model_info=ModelInfo(vision=False, function_calling=True, json_output=False,
                             family="unknown", structured_output=False),
        temperature=0.1,
        max_tokens=2500,
        max_retries=6,
        timeout=90,
    )


# ---------------------------------------------------------------------------
# 2. Workspace and task description
# ---------------------------------------------------------------------------
def prepare_workspace(work_dir=HERE / "workspace"):
    """Copy the data files into the folder where the Executor runs code."""
    work_dir = Path(work_dir)
    (work_dir / "data").mkdir(parents=True, exist_ok=True)
    for f in (HERE / "data").glob("*.csv"):
        shutil.copy(f, work_dir / "data" / f.name)
    return work_dir


def describe_data(work_dir):
    """A short description of the available files, given to the agents with every task."""
    import pandas as pd
    lines = ["Available data files (inside the Executor's working folder):"]
    for f in sorted((Path(work_dir) / "data").glob("*.csv")):
        df = pd.read_csv(f, dtype=str)
        machines = sorted(df["machine_id"].unique()) if "machine_id" in df else []
        lines.append(f"- data/{f.name}: {len(df)} rows, columns {list(df.columns)}, machines {machines}")
    lines.append("Measurement column: diameter_mm (mm). Nominal diameter 25.00 mm.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. The team
# ---------------------------------------------------------------------------
def route(messages):
    """Custom speaker selection: a fixed workflow with a feedback loop.

    Returns the next agent's name. Using code instead of an extra LLM call makes
    the order predictable and saves tokens on the free tier.
    """
    chat = [m for m in messages if isinstance(m, BaseChatMessage)]
    if not chat:
        return ANALYST["name"]
    last = chat[-1].source
    return {
        "user": ANALYST["name"],
        ANALYST["name"]: DEVELOPER["name"],
        DEVELOPER["name"]: EXECUTOR["name"],
        EXECUTOR["name"]: EVALUATOR["name"],
        EVALUATOR["name"]: DEVELOPER["name"],     # not approved: back to the Developer with feedback
    }.get(last)


BLOCKED_CODE = ["import os", "import subprocess", "import shutil", "import requests", "import socket",
                "os.system", "os.remove", "rmtree", "__import__", "eval(", "exec(", "pip install", "open("]


def approve_code(request: ApprovalRequest) -> ApprovalResponse:
    """Safety check before the Executor runs model-written code on this machine.

    The analysis only needs pandas/numpy on the CSV files, so anything that touches the
    file system, the network or other processes is refused and the reason goes back
    to the Developer as an error.
    """
    found = [b for b in BLOCKED_CODE if b in request.code]
    if found:
        return ApprovalResponse(approved=False,
                                reason=f"Blocked for safety: the code uses {', '.join(found)}. "
                                       "Use only pandas and numpy to read data/ and print results.")
    return ApprovalResponse(approved=True, reason="Only data analysis code.")


def _chat_text(messages, source):
    return [m.content for m in messages
            if isinstance(m, BaseChatMessage) and m.source == source and isinstance(m.content, str)]


def analyst_needs_input(messages):
    """True when the Analyst's reply starts with MISSING INPUT (checked at the start,
    so a plan that merely mentions the phrase does not stop the chat)."""
    return any(t.strip().upper().startswith("MISSING INPUT") for t in _chat_text(messages, ANALYST["name"]))


def evaluator_approved(messages):
    """True when the Evaluator's message ends with APPROVED on its own last line,
    so feedback that happens to contain the word does not end the chat."""
    return any(t.strip().splitlines()[-1].strip().strip("*").upper() == "APPROVED"
               for t in _chat_text(messages, EVALUATOR["name"]) if t.strip())


def build_team(model_client, work_dir, max_messages=DEFAULT_MAX_MESSAGES):
    analyst = AssistantAgent(ANALYST["name"], model_client=model_client,
                             system_message=ANALYST["system_message"], description=ANALYST["description"])
    developer = AssistantAgent(DEVELOPER["name"], model_client=model_client,
                               system_message=DEVELOPER["system_message"], description=DEVELOPER["description"])
    executor = CodeExecutorAgent(EXECUTOR["name"], description=EXECUTOR["description"],
                                 code_executor=LocalCommandLineCodeExecutor(work_dir=str(work_dir), timeout=60),
                                 sources=[DEVELOPER["name"]],    # only run code written by the Developer
                                 approval_func=approve_code)     # refuse unsafe code
    evaluator = AssistantAgent(EVALUATOR["name"], model_client=model_client,
                               system_message=EVALUATOR["system_message"], description=EVALUATOR["description"])

    termination = (FunctionalTermination(evaluator_approved)
                   | FunctionalTermination(analyst_needs_input)
                   | MaxMessageTermination(max_messages))

    return SelectorGroupChat(
        [analyst, developer, executor, evaluator],
        model_client=model_client,          # only used if route() ever returns None
        selector_func=route,
        termination_condition=termination,
        allow_repeated_speaker=False,
    )


# ---------------------------------------------------------------------------
# 4. Running a task with error handling and logging
# ---------------------------------------------------------------------------
@dataclass
class RunRecord:
    title: str
    task: str
    status: str = "not run"          # approved / needs_input / stopped_at_limit / error
    stop_reason: str = ""
    final_response: str = ""
    messages: list = field(default_factory=list)   # (source, text)
    seconds: float = 0.0
    error: str = ""


def _text(m):
    content = getattr(m, "content", "")
    return content if isinstance(content, str) else str(content)


def consolidate(record):
    """Build the final response the user sees, whatever way the chat ended."""
    by = lambda name: [t for s, t in record.messages if s == name]
    if record.status == "approved":
        report = by(EVALUATOR["name"])[-1].strip()
        return report[: report.rstrip("*").rfind("APPROVED")].rstrip("* \n")
    if record.status == "needs_input":
        text = by(ANALYST["name"])[-1].strip()
        return "More information is needed: " + text[len("MISSING INPUT"):].strip(" :\n")
    if record.status == "stopped_at_limit":
        last_eval = by(EVALUATOR["name"])
        last_out = by(EXECUTOR["name"])
        return ("The team reached the message limit before the Evaluator approved a result.\n"
                + (f"Last Evaluator feedback:\n{last_eval[-1]}\n" if last_eval else "")
                + (f"Last executed output:\n{last_out[-1]}" if last_out else "No code was executed."))
    return f"The run failed: {record.error}"


async def run_task(model_client, title, task, work_dir, max_messages=DEFAULT_MAX_MESSAGES, show=True):
    """Run one task through the team and return a RunRecord. Never raises."""
    record = RunRecord(title=title, task=task)
    if not task or not task.strip():
        record.status, record.error = "error", "Empty task."
        record.final_response = consolidate(record)
        return record

    full_task = f"{task.strip()}\n\n{describe_data(work_dir)}"
    team = build_team(model_client, work_dir, max_messages)
    start = time.perf_counter()
    try:
        result: TaskResult = await team.run(task=full_task)
        record.messages = [(m.source, _text(m)) for m in result.messages if isinstance(m, BaseChatMessage)]
        record.stop_reason = result.stop_reason or ""
        chat = [m for m in result.messages if isinstance(m, BaseChatMessage)]
        if evaluator_approved(chat):
            record.status = "approved"
        elif analyst_needs_input(chat):
            record.status = "needs_input"
        elif "Maximum number of messages" in record.stop_reason:
            record.status = "stopped_at_limit"
        else:
            record.status = "stopped"
    except Exception as err:                       # API errors after retries, network, etc.
        record.status, record.error = "error", f"{type(err).__name__}: {err}"
    record.seconds = round(time.perf_counter() - start, 1)
    record.final_response = consolidate(record)
    if show:
        print_record(record)
    return record


def print_record(record, width=600):
    print(f"\n{'=' * 90}\n{record.title}\n{'=' * 90}")
    for i, (src, text) in enumerate(record.messages, 1):
        if src == "user":
            text = text.split("\n\nAvailable data files")[0]      # hide the repeated data description
        body = text if len(text) <= width else text[:width] + f" ... [{len(text) - width} more characters in log]"
        print(f"\n--- [{i}] {src} ---\n{body}")
    print(f"\nSTATUS: {record.status} | messages: {len(record.messages)} | {record.seconds} s"
          f"\nSTOP REASON: {record.stop_reason or record.error}")
    print(f"\nFINAL RESPONSE:\n{record.final_response}")


def save_log(record, folder=HERE / "logs"):
    """Write the full conversation to logs/<title>.md."""
    folder = Path(folder)
    folder.mkdir(exist_ok=True)
    slug = "".join(c if c.isalnum() else "_" for c in record.title.lower()).strip("_")[:60]
    lines = [f"# {record.title}", "", f"**Task:** {record.task}", "",
             f"**Status:** {record.status}  ", f"**Stop reason:** {record.stop_reason or record.error}  ",
             f"**Messages:** {len(record.messages)}  ", f"**Time:** {record.seconds} s", "", "## Conversation", ""]
    for i, (src, text) in enumerate(record.messages, 1):
        lines += [f"### [{i}] {src}", "", text, ""]
    lines += ["## Final response", "", record.final_response, ""]
    path = folder / f"{slug}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
