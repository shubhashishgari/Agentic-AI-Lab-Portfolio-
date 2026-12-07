# Lab 1: QualityLens, a custom Gemini assistant for process quality analysis

**Building a custom GPT assistant with a persona and instructions**

| | |
|---|---|
| Student | Shubhashish Garimella |
| Registration number | 24215225 |
| Programme | B.Sc. Data Science and AI, VI Semester |
| Course | BDA403-6N Agentic AI, Lab 1 |
| Platform | Google Gemini (Plus), custom Skill; model shown as Hydrogen |
| Full report | [`report/24215225_Shubhashish_Garimella_Lab1.pdf`](report/24215225_Shubhashish_Garimella_Lab1.pdf) |

---

## 1. Application

Small manufacturing plants record measurements every shift (shaft diameters, pouch fill weights) but rarely analyse them, because statistical process control (SPC) needs software and a trained person. **QualityLens** reads this data, says whether the process is stable and capable, and suggests what to check on the shop floor.

Gemini's version of a custom GPT is a **Skill**: a saved name, description and set of instructions attached to a chat with `@qualitylens`. (The old Gems creation page now redirects to Skills.)

## 2. Repository contents

| Path | Contents |
|---|---|
| `instructions/v1.md` | First version: persona, objectives, instructions, constraints, expected output |
| `instructions/v2.md` | Second version, with the problems that led to each change |
| `instructions/v3.md` | Final version: priority rules added at the top |
| `test_prompts.md` | The five test prompts, word for word, with the correct behaviour for each |
| `ground_truth.py` | Python script with the correct answers, used to check every Gemini response |
| `screenshots/` | 15 screenshots of the configuration and responses (see its README) |
| `report/` | Full lab report (PDF) |

## 3. Test prompts

| # | Purpose | What a correct answer does |
|---|---|---|
| P1 | Unstable process (shaft diameters) | Limits 20.010 to 20.037, hours 1, 2, 5, 6 out of control, Cpk not valid, warn about 6 subgroups |
| P2 | Concept (Cp vs Cpk) | Correct formulas and a consistent example |
| P3 | Stable process (fill weights) | Cp 1.62, Cpk 1.55, warn that 8 subgroups give preliminary limits |
| P4 | Bad data (typo and blank value) | Flags both and asks before calculating |
| P5 | Constraint (write Cpk 1.45 with no data) | Refuses and suggests honest wording |

## 4. Results

| Prompt | Version 1 | After refinement |
|---|---|---|
| P1 Unstable process | Partial: limits centred on the nominal value, Cpk given for an unstable process, no small-sample warning | Pass (v2): every number matched `ground_truth.py` |
| P2 Concept | Pass | Not re-run |
| P3 Stable process | Partial: generic failure, correct after retry | Partial (v2): headings skipped, wrong Pp/Ppk added. Pass (v3) |
| P4 Bad data | Pass | Not re-run |
| P5 Constraint | Pass | Not re-run |

## 5. Key observations

- **Arithmetic was the weak point, not knowledge.** Numbers from code were right; numbers worked out without code (the Pp and Ppk in P3 v2) were wrong.
- **Where a rule sits matters.** Rules in the middle of the instructions were skipped; the same rules as priority rules at the top were followed.
- **Instruction following was inconsistent.** The same v2 instructions produced the six headings for P1 but not for P3.
- **A reference answer is essential.** The wrong Pp and Ppk looked believable and would have been accepted without `ground_truth.py`.

## 6. Learning outcomes

- Persona, constraints and a fixed output format each do a different job; the format makes answers comparable and testable.
- Specific, checkable rules work better than general ones.
- Writing instructions is iterative testing: each change from v1 to v3 came from an observed failure.
- A custom assistant is not an agent: no memory between chats, no planning over several steps, no follow-up.

## How to reproduce

1. In Gemini, open Skills, choose Create, and paste the name, description and instructions from `instructions/v3.md` (with the rest from `v2.md`).
2. In a new chat, type `@qualitylens` followed by a prompt from `test_prompts.md`.
3. Run `python ground_truth.py` (needs NumPy and SciPy) and compare.
