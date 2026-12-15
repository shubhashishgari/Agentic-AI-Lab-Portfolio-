# Lab 10: Systematic Prompt Engineering with Evaluation Rubrics

Shubhashish Garimella (24215225) · B.Sc. Data Science and AI, VI Semester · BDA403-6N Agentic AI

## Objective

Improve a prompt step by step with known prompt-engineering techniques, and measure each version with a rubric, automatic checks and an LLM judge instead of judging the outputs by feel.

## The application

The lab brief sets the scenario: **CampusBot quiz generator**. CampusBot writes a 5-question multiple-choice quiz on a syllabus topic for 6th-semester students. Every question needs 4 options, exactly one correct answer, a one-line explanation and a difficulty level, and the whole quiz must come back as JSON. (The rest of this portfolio uses QualityLens; this lab follows the scenario given in its brief.)

The model is Gemini Flash through Google's OpenAI-compatible endpoint, called with the `openai` Python SDK, at temperature 0.7 for generation and 0 for the judge, with 10 seconds between calls for the free tier.

## Architecture

```
prompts/v1..v5.txt ──┐
5 topics ────────────┼──> generate: 5 versions × 5 topics × 3 runs = 75 calls ──> results.csv
                     │                                                              │
                     │                 ┌────────────────────────────────────────────┤
                     │                 ▼                                            ▼
                     │     check: Python auto-checks               run 1 of each version × topic (25)
                     │     (JSON, 5 questions, 4 options,           ├── human_scores.csv (me, rubric)
                     │      one valid answer) → auto_checks.csv     └── judge: prompts/judge.txt → judge_scores.csv
                     │                 │                                            │
                     └─────────────────┴──────────> compare ◄───────────────────────┘
                                     results_table.md, human_vs_judge_differences.csv, avg_score_per_version.png
```

## Task 1: Test set and rubric

**Topics** (from the BDA403-6N syllabus):

1. Behaviour trees: sequence, selector and decorator nodes
2. Retrieval-augmented generation (RAG) and vector databases
3. CrewAI agents, tasks and processes (sequential vs hierarchical)
4. PEAS descriptions and task environment properties
5. Reactive vs deliberative vs hybrid agent architectures

**Rubric** (each criterion scored 1 to 5 for the whole quiz; 2 and 4 sit between the descriptions):

| Criterion | 1 | 3 | 5 |
|---|---|---|---|
| Correctness | Two or more keyed answers are wrong | One keyed answer is wrong or arguable | Every keyed answer is right and its explanation supports it |
| Options quality: exactly one correct option, good distractors | Several questions have no correct option, two correct options, or silly distractors | One correct option each, but some distractors are obviously wrong | Exactly one correct option each, and every distractor is plausible to a weak student |
| Clarity | Several questions are vague or can be read two ways | Mostly clear, one or two awkward stems | Every stem is short, specific and has one reading |
| Difficulty matches the label | Labels missing or mostly wrong | Labels present, one or two don't fit | Every label fits: easy = recall, medium = apply or compare, hard = reason about a new case |
| Format: valid JSON, all fields present | Not parseable as JSON | Parseable only after removing fences or extra text, or a field is missing | Clean JSON with every field for all 5 questions |

The same rubric text is given to the judge (`RUBRIC` in `lab10_prompts.py`).

## Task 2: Prompt versions and change log

Each version keeps everything from the one before and adds one technique.

| Version | File | What changed | Why |
|---|---|---|---|
| v1 | [`prompts/v1.txt`](prompts/v1.txt) | Baseline, one sentence: "Create a 5-question multiple-choice quiz on {topic}." | Zero-shot reference point |
| v2 | [`prompts/v2.txt`](prompts/v2.txt) | + Role and audience: university examiner, 6th-semester B.Sc. Data Science and AI, course Agentic AI | Sets the level and tone, so questions are not school-level or research-level |
| v3 | [`prompts/v3.txt`](prompts/v3.txt) | + Constraints and exact JSON schema: 5 questions, options A to D, one correct, plausible distractors, explanation ≤ 25 words, 2 easy / 2 medium / 1 hard, "return ONLY valid JSON" | The format and distractor rules are what the auto-checks and rubric test, so the model should be told them |
| v4 | [`prompts/v4.txt`](prompts/v4.txt) | + One complete example question in the required JSON (a PEAS question on a different topic) | Shows the exact shape of a good item: plausible distractors, short explanation, correct difficulty label |
| v5 | [`prompts/v5.txt`](prompts/v5.txt) | + Silent self-check before replying: solve each question without the key, check the answer letter and explanation, check the difficulty labels, check the JSON | Catches wrong keys and two-correct-option questions, the errors the earlier versions can't see |

The judge prompt is [`prompts/judge.txt`](prompts/judge.txt): it gives the model the rubric and the quiz, asks it to be strict, and asks for `{"criterion": {"score": 1-5, "reason": "..."}}` JSON for all five criteria.

## Task 3: Runs and automatic checks

`python lab10_prompts.py generate` runs every version on every topic 3 times (75 outputs) and saves `results.csv` with `version, topic, run, output` after each call, so a stopped run resumes where it left off.

`python lab10_prompts.py check` scores each output in Python ([`auto_checks.csv`](auto_checks.csv)):

| Check | Pass when |
|---|---|
| `valid_json` | The whole reply parses with `json.loads`, with no fences or text around it |
| `json_after_cleanup` | JSON can be recovered after removing fences or text (reported, not counted as a pass) |
| `five_questions` | The question list has exactly 5 items |
| `four_options_each` | Every question has exactly 4 options |
| `one_valid_answer_each` | Every question has one answer, and it is an option letter or exactly one option's text |
| `explanation_and_difficulty` | Every question has an explanation and an easy/medium/hard label (reported separately) |
| `pass_all` | The first four checks all pass |

`python lab10_prompts.py selftest` runs the checks on 8 hand-made outputs (clean JSON, fenced JSON, text before the JSON, 4 questions, 3 options, answer "E", answer given as option text, plain-text quiz); all 8 give the expected result.

**Pass rate per version:** see [`outputs/results_table.md`](outputs/results_table.md) and the results table in Task 5.

## Task 4: Human scores and LLM-as-judge

- **a) Human:** `python lab10_prompts.py human-sheet` writes `human_scores.csv` with run 1 of every version and topic (25 outputs). I scored each one on the five criteria with the rubric above.
- **b) Judge:** `python lab10_prompts.py judge` sends the same 25 outputs to the judge prompt at temperature 0 and saves the five scores and reasons in `judge_scores.csv`.
- **c) Comparison:** `python lab10_prompts.py compare` lists every output where the judge and I differ by more than 1 point on a criterion in [`outputs/human_vs_judge_differences.csv`](outputs/human_vs_judge_differences.csv), with the judge's reason.

## Task 5: Results and analysis

`python lab10_prompts.py compare` builds the table and the chart.

| Version | Auto-check pass rate | Avg human score | Avg judge score | Consistency across 3 runs |
|---|---|---|---|---|
| v1 | | | | |
| v2 | | | | |
| v3 | | | | |
| v4 | | | | |
| v5 | | | | |

Consistency is the share of topics on which all 3 runs got the same auto-check result.

![Average score per version](outputs/avg_score_per_version.png)

## Files

```
Lab10-CampusBot-Prompt-Engineering-Rubrics/
├── lab10_prompts.py        generate, check, human-sheet, judge, compare, selftest
├── prompts/                v1.txt … v5.txt and judge.txt
├── results.csv             all 75 outputs (version, topic, run, output)
├── auto_checks.csv         automatic checks per output
├── human_scores.csv        my rubric scores (25 outputs)
├── judge_scores.csv        judge scores and reasons (25 outputs)
├── outputs/                results table, human vs judge differences, bar chart
├── .env.example            GEMINI_API_KEY= and GEMINI_MODEL=
├── .gitignore              .env is never committed
└── requirements.txt
```

## Installation and execution

```bash
cd Lab10-CampusBot-Prompt-Engineering-Rubrics
pip install -r requirements.txt
cp .env.example .env               # then paste your key from aistudio.google.com into .env

python lab10_prompts.py selftest   # no key needed
python lab10_prompts.py generate   # 75 calls, about 15 minutes with the 10 s pauses
python lab10_prompts.py check
python lab10_prompts.py human-sheet   # then fill in human_scores.csv
python lab10_prompts.py judge         # 25 calls
python lab10_prompts.py compare
```

The model name comes from `GEMINI_MODEL` in `.env` (default `gemini-3.6-flash`; copy the current free Flash name from AI Studio if it changes). Rate-limit and server errors are retried with waits of 30, 60, 90 and 120 seconds.

## Security

- The API key is read from `.env` (`GEMINI_API_KEY`) and is never printed or written to any output file. `.env` is in `.gitignore`; only `.env.example` is committed.
- Prompts and outputs contain only syllabus topics, no personal data.
