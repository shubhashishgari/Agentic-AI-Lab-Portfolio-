# Lab 5: AutoGen Multi-Agent System with Group Chat Collaboration

Shubhashish Garimella (24215225) · B.Sc. Data Science and AI, VI Semester · BDA403-6N Agentic AI

## Objective

Build a team of AI agents in Microsoft AutoGen that work together in a group chat to solve one task, each with its own role and instructions, on a free-tier LLM. The chat must end in a controlled way (termination conditions and a message limit), give the user one consolidated answer, and handle errors and bad input.

## The application

The team is the investigation desk of **QualityLens**, the process-quality assistant used across this portfolio. A quality engineer asks a question about shaft-diameter measurements (nominal 25.00 mm) from three machines, for example "is each machine stable and capable against 24.95 to 25.05 mm, and which one needs attention first?". The team plans the analysis, writes and runs real Python on the data, checks the numbers, and only then reports.

A single LLM answering this tends to state numbers it never computed. Splitting the work means every number in the final report comes from code that actually ran, and a separate agent checks it before the user sees it.

## Agents and personas

| Agent | AutoGen type | Persona and job | Ends the chat when |
|---|---|---|---|
| **Analyst** | `AssistantAgent` | Data analyst. Checks the request is complete (file exists, machine exists, spec limits given if Cp/Cpk asked). Replies `READY` + a numbered plan, or `MISSING INPUT` + what is missing. Never writes code or numbers. | reply starts with `MISSING INPUT` |
| **Developer** | `AssistantAgent` | Python developer. Writes one complete pandas script for the plan or the feedback: numeric coercion, I-MR sigma = mean moving range / 1.128, Cp and Cpk formulas, labelled prints. Resends the full script when corrected. | never |
| **Executor** | `CodeExecutorAgent` (no LLM) | Runs the Developer's code in `workspace/` after a safety check and returns the real output. | never |
| **Evaluator** | `AssistantAgent` | Result reviewer. Checks the executed output against the request: unanswered parts, impossible numbers, Cpk on an unstable process, invented spec limits, plausibility for 25 mm shafts. Sends feedback, or writes the final report (verdict, table copied from output, 2 to 3 shop-floor actions). | report ends with `APPROVED` on its own line |

Three AI agents with personas plus one tool agent. The full system instructions are in [`agents/personas.py`](agents/personas.py), kept apart from the chat logic so they can be reviewed and changed on their own.

## Architecture

![Architecture](docs/architecture.png)

- **Group chat:** `SelectorGroupChat` with a custom `selector_func` (`route()` in [`quality_team.py`](quality_team.py)). The speaking order is fixed by the workflow: user → Analyst → Developer → Executor → Evaluator, and Evaluator → Developer when there is feedback. This saves one LLM call per turn compared with letting the model pick the next speaker, which matters on the free tier.
- **LLM:** Groq free tier through AutoGen's `OpenAIChatCompletionClient` (OpenAI-compatible endpoint), model `openai/gpt-oss-120b`, temperature 0.1. `pick_model()` falls back to other Groq models if it is not available.
- **Consolidated response:** `consolidate()` turns the run into one answer: the Evaluator's report if approved, the Analyst's explanation if input is missing, or a clear fallback (last feedback + last real output) if the message limit was hit.
- **Logs:** every run is saved as Markdown in [`logs/`](logs).

## Termination conditions

Combined with `|`, so the first one met stops the chat:

1. `FunctionalTermination(evaluator_approved)`: the Evaluator's message ends with `APPROVED` alone on the last line.
2. `FunctionalTermination(analyst_needs_input)`: the Analyst's reply starts with `MISSING INPUT`.
3. `MaxMessageTermination(14)`: hard limit on the number of messages (configurable per run).

The first two check position (last line, first line), not "the word appears anywhere". The reason is explained under Debugging below.

## Error handling

| Problem | What happens |
|---|---|
| Empty task | Rejected before the team starts, status `error` |
| Missing file, unknown machine, no spec limits for Cpk | Analyst stops with `MISSING INPUT` and says what is needed |
| Generated code crashes (e.g. `FileNotFoundError`) | Executor returns the traceback, Evaluator sends it back to the Developer as feedback |
| Unsafe code (`import os`, `subprocess`, `open(`, `eval(`, `pip install` ...) | `approve_code()` blocks it before execution and tells the Developer why |
| Code runs forever | `LocalCommandLineCodeExecutor(timeout=60)` |
| Wrong or impossible numbers | Evaluator rejects them (plausibility rules in its persona) |
| Endless feedback loop | `MaxMessageTermination` stops it, fallback answer still returned |
| Groq rate limit (429) or timeout | Client retries up to 6 times with backoff; any remaining exception is caught in `run_task()` and reported as status `error` |
| API key | Read from Colab Secrets or the `GROQ_API_KEY` environment variable; never printed in full, never committed |

## Files

```
Lab05-AutoGen-MultiAgent-GroupChat/
├── Lab05_QualityLens_MultiAgent.ipynb   executed notebook (run 2, all outputs)
├── quality_team.py                      model client, routing, safety check, team, run, consolidate, logs
├── agents/personas.py                   personas and system instructions
├── tests/test_team_offline.py           9 offline tests (no API key needed)
├── data/                                shaft_diameters.csv (300 rows, M1 to M3), test_messy_M1.csv
├── logs/                                group chat log of each test scenario
├── screenshots/                         Colab screenshots of the live run
├── docs/architecture.png (.dot)         architecture diagram
├── runs/run1_first_live_run.ipynb       first live run, kept as evidence of the bug that was fixed
└── requirements.txt
```

## Installation, configuration and execution

**Google Colab (how it was run)**

1. Get a free API key at [console.groq.com](https://console.groq.com/keys).
2. In Colab, open the key icon (Secrets), add `GROQ_API_KEY` and switch on notebook access.
3. Open `Lab05_QualityLens_MultiAgent.ipynb` and choose Runtime → Run all. The first cell clones this repository and installs `requirements.txt`.

**Local**

```bash
git clone https://github.com/shubhashishgari/Agentic-AI-Lab-Portfolio-.git
cd Agentic-AI-Lab-Portfolio-/Lab05-AutoGen-MultiAgent-GroupChat
pip install -r requirements.txt
export GROQ_API_KEY=...            # Windows: set GROQ_API_KEY=...
python -m pytest -q tests          # offline tests, no key needed
jupyter notebook Lab05_QualityLens_MultiAgent.ipynb
```

Or from Python:

```python
import asyncio, quality_team as qt
key = qt.load_key()
client = qt.make_model_client(key, qt.pick_model(key))
rec = asyncio.run(qt.run_task(client, "demo", "Mean and std of diameter_mm for M2 in data/shaft_diameters.csv", qt.prepare_workspace()))
print(qt.consolidate(rec))
```

Versions used in the live run: `autogen-agentchat` 0.7.5 and `autogen-ext[openai]` 0.7.5 on Google Colab.

## Test results (live run 2, Groq `openai/gpt-oss-120b`)

| # | Scenario | Task | Status | Msgs | Time |
|---|---|---|---|---|---|
| 1 | Simple | Mean and std of M1 | approved | 5 | 6.9 s |
| 2 | Complex | Mean, std, I-MR stability, Cp, Cpk for M1 to M3, rank by attention | approved after 1 feedback round | 8 | 47.2 s |
| 3 | Feedback and refinement | Mean and std of M1 from the messy file | approved after 1 feedback round | 8 | 39.6 s |
| 4 | Invalid input | Cpk for machine M9 | needs_input | 2 | 0.6 s |
| 5 | Termination | Test 2 task with `max_messages=4` | stopped_at_limit | 4 | 3.9 s |

Full conversations: [`logs/`](logs). Screenshots: [`screenshots/`](screenshots).

**Test 1, simple.** Analyst: READY with a 4-step plan. Developer wrote the script, Executor returned mean 24.9999 mm and std 0.0096 mm, Evaluator approved with a table and three actions. One pass, no feedback needed.

**Test 2, complex.** The first script got every number right but ranked the machines in the wrong order (M3 last although it is the only unstable machine). The Evaluator caught it: "the final ranking does **not** follow the requested priority ... Machine M3 is unstable and should be ranked highest". The Developer rewrote the ranking, the Executor ran it again, and the Evaluator approved:

| Machine | Mean (mm) | Std (mm) | Stable (I-MR) | Cp | Cpk |
|---|---|---|---|---|---|
| M1 | 24.9999 | 0.0096 | Yes | 1.7194 | 1.7164 |
| M2 | 25.0249 | 0.0098 | Yes | 1.5158 | 0.7599 |
| M3 | 25.0072 | 0.0210 | No (2 points outside) | 1.2512 | N/A |

Actions: investigate M3's instability first, re-centre M2 (mean sits 0.025 mm above nominal, so Cpk is low although Cp is fine), keep monitoring M1. The Evaluator correctly withheld Cpk for M3. I checked all of these values with a separate pandas calculation and they match to 4 decimals.

**Test 3, feedback and refinement.** The messy file has text values and impossible readings. The first script dropped the 2 text rows but kept -25.003, 250.02 and 2.5011, giving mean 29.0142 mm and std 37.8576 mm. The Evaluator rejected this as implausible for 25 mm shafts and asked for values that are zero, negative or more than 1 mm from the median to be removed and listed. The second script removed exactly those 3 values and gave mean 25.0006 mm, std 0.0091 mm, stable process. Approved.

**Test 4, invalid input.** The Analyst replied MISSING INPUT: M9 is not in the data (only M1 to M3) and no spec limits were given. The chat stopped after 2 messages and no code was written or run.

**Test 5, termination.** With a 4-message limit the chat stopped after the Executor, before the Evaluator could review. The user still got a consolidated answer that says plainly the result was not approved and shows the last real output, so nothing unreviewed is presented as final.

**Offline tests.** `tests/test_team_offline.py` uses AutoGen's `ReplayChatCompletionClient` (scripted replies, real code execution) to test routing, the feedback loop, both stop conditions, the message limit fallback, a crashing script, an empty task, log saving, the unsafe-code block, and a regression test for the run 1 bug. 9 passed, locally and in Colab.

## Debugging: what went wrong in run 1

The first live run ([`runs/run1_first_live_run.ipynb`](runs/run1_first_live_run.ipynb)) showed two real problems that the offline tests had not caught:

1. **Premature stop.** The Analyst was told to "end with NEED_INPUT" if input was missing. The model wrote valid plans for Tests 1, 2 and 5 and still appended NEED_INPUT, and `TextMentionTermination` stops on any mention of the word. Three of five tests ended after two messages. Fix: the Analyst now has to start with `READY` or `MISSING INPUT`, the Evaluator must put `APPROVED` alone on the last line, and both conditions became `FunctionalTermination` checks on that position. A regression test covers a plan that mentions the keyword without meaning it.
2. **Wrong numbers approved.** In Test 3 the Evaluator approved a mean of 29.01 mm for a 25 mm shaft, and the Developer used the observed min and max as spec limits. Fix: plausibility rules for this plant in the Evaluator persona, and a rule that the Developer may only use spec limits the user gave.

Run 2 (above) is after these fixes. The lesson for me was that offline tests with scripted replies check the plumbing, but only a live run shows how the model actually reads the instructions.

## Reflection

**How does a multi-agent group chat improve on a single agent here?** Separation of duties. The Analyst can refuse a bad request before any cost is spent, the Executor makes every number come from real code, and the Evaluator is a second pair of eyes with a different instruction set. In Tests 2 and 3 the first answer was wrong in a way a single agent would have shown the user directly; the Evaluator caught both.

**Why do personas and system instructions matter?** They decide what each agent is allowed to do. Telling the Analyst never to write numbers and the Evaluator to copy numbers only from executed output is what keeps the report honest. Run 1 also showed the other side: small wording choices (where a keyword goes) change behaviour, so instructions need to be tested like code.

**Why are termination conditions and a message limit needed?** Without them a disagreement between Developer and Evaluator could loop forever and burn the free-tier quota. The keyword conditions end the chat as soon as the job is done or impossible, and the message limit is the safety net. Test 5 showed the limit working and the fallback answer staying honest.

**What was hard?** Choosing the next speaker reliably. Letting the LLM select speakers costs an extra call per turn and can pick the wrong agent, so I used a deterministic `selector_func` because the workflow is fixed. Free-tier rate limits and the reasoning model's token use also meant adding retries, pauses between tests, and higher `max_tokens`.

**What would I improve?** Run the generated code in a Docker executor instead of the local one, let the Evaluator see the code as well as the output, add a human approval step before a report goes to the shop floor (AutoGen's `UserProxyAgent`), and evaluate more tasks to measure how often the first answer needs feedback.

## Security

No API key is in this repository or in any notebook output (only the first 4 characters are printed to confirm it loaded). Keys come from Colab Secrets or environment variables, and the workspace folder where generated code runs is git-ignored.
