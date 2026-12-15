"""Lab 10: CampusBot quiz generator, systematic prompt engineering with evaluation rubrics.

BDA403-6N Agentic AI, Shubhashish Garimella (24215225)

Five prompt versions (prompts/v1.txt ... v5.txt) each add one technique. Every version is run on
every topic 3 times (5 x 5 x 3 = 75 outputs) at temperature 0.7, checked automatically, and one run
per version per topic is scored with the rubric by a human and by an LLM judge.

Run, in this order:
    python lab10_prompts.py generate      # Task 3: 75 calls -> results.csv (resumes if stopped)
    python lab10_prompts.py check         # Task 3: automatic checks -> auto_checks.csv, pass rate per version
    python lab10_prompts.py human-sheet   # Task 4a: human_scores.csv to fill in by hand (run 1 of each)
    python lab10_prompts.py judge         # Task 4b: 25 judge calls -> judge_scores.csv
    python lab10_prompts.py compare       # Task 4c + 5: comparison, results table, chart -> outputs/
    python lab10_prompts.py selftest      # checks the auto-check code on hand-made outputs, no key needed

The Gemini key is read from GEMINI_API_KEY in .env and never printed.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPTS = HERE / "prompts"
OUT = HERE / "outputs"
RESULTS = HERE / "results.csv"
AUTO = HERE / "auto_checks.csv"
HUMAN = HERE / "human_scores.csv"
JUDGE = HERE / "judge_scores.csv"

VERSIONS = ["v1", "v2", "v3", "v4", "v5"]
TOPICS = [
    "Behaviour trees: sequence, selector and decorator nodes",
    "Retrieval-augmented generation (RAG) and vector databases",
    "CrewAI agents, tasks and processes (sequential vs hierarchical)",
    "PEAS descriptions and task environment properties",
    "Reactive vs deliberative vs hybrid agent architectures",
]
RUNS = 3
TEMPERATURE = 0.7
SLEEP = 10                       # seconds between calls, free-tier limit
CRITERIA = ["correctness", "options_quality", "clarity", "difficulty_match", "format"]

RUBRIC = """\
1. Correctness: 1 = two or more keyed answers are wrong; 3 = one keyed answer is wrong or arguable; 5 = every keyed answer is right and the explanation supports it.
2. Options quality (exactly one correct option, good distractors): 1 = several questions have no correct option, two correct options, or silly distractors; 3 = one correct option each, but some distractors are obviously wrong; 5 = exactly one correct option each and every distractor is plausible to a weak student.
3. Clarity: 1 = several questions are vague or can be read two ways; 3 = mostly clear, one or two awkward stems; 5 = every stem is short, specific and has one reading.
4. Difficulty matches the label: 1 = labels missing or mostly wrong; 3 = labels present, one or two do not fit; 5 = every label fits (easy = recall, medium = apply or compare, hard = reason about a new case).
5. Format (valid JSON, all fields present): 1 = not parseable as JSON; 3 = parseable after removing fences or extra text, or a field is missing; 5 = clean JSON with every field for all 5 questions."""


# ---------------------------------------------------------------------------
# model access
# ---------------------------------------------------------------------------
def client():
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env")
    except ImportError:
        pass
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
    from openai import OpenAI
    return OpenAI(api_key=key, base_url="https://generativelanguage.googleapis.com/v1beta/openai/")


def model_name():
    return os.getenv("GEMINI_MODEL", "gemini-3.6-flash")


def call(c, prompt, temperature):
    for attempt in range(5):
        try:
            r = c.chat.completions.create(model=model_name(), temperature=temperature,
                                          messages=[{"role": "user", "content": prompt}])
            return r.choices[0].message.content or ""
        except Exception as e:                       # 429 / 503 on the free tier
            wait = 30 * (attempt + 1)
            print(f"   API error ({type(e).__name__}), retrying in {wait}s")
            time.sleep(wait)
    return "ERROR: no response after 5 attempts"


def prompt_for(version, topic):
    return (PROMPTS / f"{version}.txt").read_text(encoding="utf-8").format(topic=topic)


# ---------------------------------------------------------------------------
# Task 3: generate the 75 outputs
# ---------------------------------------------------------------------------
def read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def cmd_generate():
    c = client()
    rows = read_csv(RESULTS)
    done = {(r["version"], r["topic"], r["run"]) for r in rows if not r["output"].startswith("ERROR")}
    rows = [r for r in rows if (r["version"], r["topic"], r["run"]) in done]
    total = len(VERSIONS) * len(TOPICS) * RUNS
    for v in VERSIONS:
        for t in TOPICS:
            for run in range(1, RUNS + 1):
                if (v, t, str(run)) in done:
                    continue
                print(f"[{len(rows) + 1}/{total}] {v} | {t[:40]} | run {run}")
                out = call(c, prompt_for(v, t), TEMPERATURE)
                rows.append({"version": v, "topic": t, "run": str(run), "output": out})
                write_csv(RESULTS, rows, ["version", "topic", "run", "output"])   # save after every call
                time.sleep(SLEEP)
    print(f"Saved {len(rows)} outputs to {RESULTS.name}")


# ---------------------------------------------------------------------------
# Task 3: automatic checks
# ---------------------------------------------------------------------------
def parse(output):
    """Return (data, strict). strict=True only if the whole output is JSON with nothing around it."""
    text = output.strip()
    try:
        return json.loads(text), True
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)      # fenced JSON
    candidate = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(candidate), False
    except (json.JSONDecodeError, ValueError):
        return None, False


def questions_of(data):
    if isinstance(data, dict):
        for key in ("questions", "quiz", "items"):
            if isinstance(data.get(key), list):
                return data[key]
    if isinstance(data, list):
        return data
    return None


def option_letters(q):
    opts = q.get("options")
    if isinstance(opts, dict):
        return [str(k).strip().upper() for k in opts]
    if isinstance(opts, list):
        return [chr(65 + i) for i in range(len(opts))]
    return []


def answer_ok(q):
    """Exactly one answer, and it names one of the options (letter, or the option's own text)."""
    ans = q.get("answer", q.get("correct_answer", q.get("correct")))
    if not isinstance(ans, str) or not ans.strip():
        return False
    ans = ans.strip()
    letters = option_letters(q)
    if ans.upper().rstrip(").") in letters:
        return True
    opts = q.get("options")
    texts = list(opts.values()) if isinstance(opts, dict) else (opts or [])
    return sum(str(t).strip().lower() == ans.lower() for t in texts) == 1


def check(output):
    data, strict = parse(output)
    qs = questions_of(data) if data is not None else None
    r = {"valid_json": data is not None and strict, "json_after_cleanup": data is not None,
         "five_questions": bool(qs) and len(qs) == 5}
    qs = qs or []
    r["four_options_each"] = bool(qs) and all(len(option_letters(q)) == 4 for q in qs)
    r["one_valid_answer_each"] = bool(qs) and all(answer_ok(q) for q in qs)
    r["explanation_and_difficulty"] = bool(qs) and all(
        q.get("explanation") and str(q.get("difficulty", "")).lower() in ("easy", "medium", "hard") for q in qs)
    r["pass_all"] = all(r[k] for k in ("valid_json", "five_questions", "four_options_each",
                                       "one_valid_answer_each"))
    return r


CHECK_FIELDS = ["valid_json", "json_after_cleanup", "five_questions", "four_options_each",
                "one_valid_answer_each", "explanation_and_difficulty", "pass_all"]


def cmd_check():
    rows = read_csv(RESULTS)
    if not rows:
        sys.exit("results.csv is empty. Run: python lab10_prompts.py generate")
    out = []
    for r in rows:
        out.append({"version": r["version"], "topic": r["topic"], "run": r["run"], **check(r["output"])})
    write_csv(AUTO, out, ["version", "topic", "run"] + CHECK_FIELDS)
    print(f"{'version':8} " + " ".join(f"{k[:14]:>15}" for k in CHECK_FIELDS))
    for v in VERSIONS:
        vr = [o for o in out if o["version"] == v]
        if vr:
            print(f"{v:8} " + " ".join(f"{sum(o[k] for o in vr) / len(vr):>15.0%}" for k in CHECK_FIELDS))
    print(f"Saved per-output checks to {AUTO.name}")


# ---------------------------------------------------------------------------
# Task 4: human sheet and LLM judge
# ---------------------------------------------------------------------------
def scored_rows():
    """Run 1 of every version and topic: the 25 outputs scored by hand and by the judge."""
    return [r for r in read_csv(RESULTS) if r["run"] == "1"]


def cmd_human_sheet():
    rows = scored_rows()
    if HUMAN.exists():
        sys.exit(f"{HUMAN.name} already exists; not overwriting your scores.")
    out = [{"version": r["version"], "topic": r["topic"], **{c: "" for c in CRITERIA}, "note": ""} for r in rows]
    write_csv(HUMAN, out, ["version", "topic"] + CRITERIA + ["note"])
    print(f"Wrote {HUMAN.name}: score each of the {len(out)} rows 1-5 using the rubric in the README.")


def cmd_judge():
    c = client()
    template = (PROMPTS / "judge.txt").read_text(encoding="utf-8")
    out = read_csv(JUDGE)
    done = {(r["version"], r["topic"]) for r in out if r.get("correctness")}
    for i, r in enumerate(scored_rows(), 1):
        if (r["version"], r["topic"]) in done:
            continue
        print(f"[judge {i}/25] {r['version']} | {r['topic'][:40]}")
        raw = call(c, template.format(topic=r["topic"], rubric=RUBRIC, output=r["output"]), 0)
        data, _ = parse(raw)
        row = {"version": r["version"], "topic": r["topic"], "raw": raw}
        for cr in CRITERIA:
            item = (data or {}).get(cr, {})
            row[cr] = item.get("score", "") if isinstance(item, dict) else item
            row[cr + "_reason"] = item.get("reason", "") if isinstance(item, dict) else ""
        out.append(row)
        write_csv(JUDGE, out, ["version", "topic"] + CRITERIA + [c + "_reason" for c in CRITERIA] + ["raw"])
        time.sleep(SLEEP)
    print(f"Saved judge scores to {JUDGE.name}")


# ---------------------------------------------------------------------------
# Task 4c and 5: compare and summarise
# ---------------------------------------------------------------------------
def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def consistency(version, auto):
    """Share of topics where all 3 runs got the same pass/fail result on the automatic checks."""
    same = 0
    for t in TOPICS:
        res = {a["pass_all"] for a in auto if a["version"] == version and a["topic"] == t}
        same += len(res) == 1
    return same / len(TOPICS)


def cmd_compare():
    OUT.mkdir(exist_ok=True)
    auto = read_csv(AUTO)
    for a in auto:
        a["pass_all"] = a["pass_all"] == "True"
    human = {(r["version"], r["topic"]): r for r in read_csv(HUMAN)}
    judge = {(r["version"], r["topic"]): r for r in read_csv(JUDGE)}

    # 4c: outputs where human and judge differ by more than 1 point on any criterion
    diffs = []
    for key, h in human.items():
        j = judge.get(key)
        if not j:
            continue
        gaps = {c: (num(j[c]) or 0) - (num(h[c]) or 0) for c in CRITERIA if num(h[c]) and num(j[c])}
        big = {c: g for c, g in gaps.items() if abs(g) > 1}
        if big:
            diffs.append({"version": key[0], "topic": key[1],
                          "criteria": "; ".join(f"{c} judge-human={g:+.0f}" for c, g in big.items()),
                          "judge_reason": " | ".join(j.get(c + "_reason", "") for c in big)})
    write_csv(OUT / "human_vs_judge_differences.csv", diffs, ["version", "topic", "criteria", "judge_reason"])

    table = []
    for v in VERSIONS:
        va = [a for a in auto if a["version"] == v]
        hv = [avg(num(h[c]) for c in CRITERIA) for (ver, _), h in human.items() if ver == v]
        jv = [avg(num(j[c]) for c in CRITERIA) for (ver, _), j in judge.items() if ver == v]
        table.append({"version": v,
                      "auto_pass_rate": f"{sum(a['pass_all'] for a in va) / len(va):.0%}" if va else "",
                      "avg_human": f"{avg(hv):.2f}" if avg(hv) is not None else "",
                      "avg_judge": f"{avg(jv):.2f}" if avg(jv) is not None else "",
                      "consistency_3_runs": f"{consistency(v, auto):.0%}" if va else ""})
    write_csv(OUT / "results_table.csv", table, list(table[0]))
    md = ["| Version | Auto-check pass rate | Avg human score | Avg judge score | Consistency across 3 runs |",
          "|---|---|---|---|---|"]
    md += [f"| {r['version']} | {r['auto_pass_rate']} | {r['avg_human']} | {r['avg_judge']} | "
           f"{r['consistency_3_runs']} |" for r in table]
    (OUT / "results_table.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nHuman vs judge: {len(diffs)} of {len(human)} outputs differ by more than 1 point on a criterion.")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    x = range(len(VERSIONS))
    hs = [num(r["avg_human"]) or 0 for r in table]
    js = [num(r["avg_judge"]) or 0 for r in table]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar([i - 0.2 for i in x], hs, width=0.4, label="Human", color="#2a6f97")
    ax.bar([i + 0.2 for i in x], js, width=0.4, label="LLM judge", color="#a9c5d8")
    ax.set_xticks(list(x), VERSIONS)
    ax.set_ylim(0, 5)
    ax.set_ylabel("Average rubric score (1-5)")
    ax.set_title("CampusBot quiz generator: average score per prompt version")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "avg_score_per_version.png", dpi=150)
    print(f"Saved chart to {OUT / 'avg_score_per_version.png'}")


# ---------------------------------------------------------------------------
# self test of the automatic checks (no API key needed)
# ---------------------------------------------------------------------------
def cmd_selftest():
    good_q = {"question": "q", "options": {"A": "a", "B": "b", "C": "c", "D": "d"}, "answer": "B",
              "explanation": "e", "difficulty": "easy"}
    good = json.dumps({"topic": "t", "questions": [dict(good_q, id=i) for i in range(1, 6)]})
    cases = {
        "clean JSON": (good, True),
        "fenced JSON": ("```json\n" + good + "\n```", False),
        "text before JSON": ("Here is your quiz:\n" + good, False),
        "only 4 questions": (json.dumps({"questions": [good_q] * 4}), False),
        "3 options": (json.dumps({"questions": [dict(good_q, options={"A": 1, "B": 2, "C": 3})] * 5}), False),
        "answer E": (json.dumps({"questions": [dict(good_q, answer="E")] * 5}), False),
        "answer as option text": (json.dumps({"questions": [dict(good_q, answer="b")] * 5}), True),
        "plain text quiz": ("1. What is RAG?\nA) ... B) ...", False),
    }
    ok = True
    for name, (text, expected) in cases.items():
        got = check(text)["pass_all"]
        ok &= got == expected
        print(f"{'PASS' if got == expected else 'FAIL'}  {name}: pass_all={got}")
    print("all checks behave as expected" if ok else "SOME CHECKS ARE WRONG")
    return ok


def main():
    cmds = {"generate": cmd_generate, "check": cmd_check, "human-sheet": cmd_human_sheet,
            "judge": cmd_judge, "compare": cmd_compare, "selftest": cmd_selftest}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]]()


if __name__ == "__main__":
    main()
