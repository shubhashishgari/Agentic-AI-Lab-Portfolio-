# Lab 2: OpenAI API Integration with Python for Chat Completions

**QualityLens: a process quality (SPC) assistant built with the OpenAI Python SDK**

| | |
|---|---|
| Student | Shubhashish Garimella |
| Registration number | 24215225 |
| Programme | B.Sc. Data Science and AI, VI Semester |
| Course | BDA403-6N Agentic AI, Lab 2 |
| Run on | Google Colab, 7 December 2026 |
| Model | `gemini-flash-lite-latest` through Gemini's OpenAI-compatible endpoint |

---

## 1. Objectives

- Build an AI assistant in Python with the **OpenAI SDK** and the **Chat Completions API**.
- Keep the API key out of the code by using **Google Colab Secrets** or an environment variable.
- Support **single-turn** questions and **multi-turn** conversations with **conversational memory**.
- Handle errors (bad input, bad key, unknown model, rate limits, timeouts) without crashing.
- Test with different queries and record what worked and what did not.

The assistant continues the QualityLens idea from Lab 1: it helps quality engineers at small plants decide whether a process is stable and capable.

**Why Gemini with the OpenAI SDK?** Gemini offers an OpenAI-compatible endpoint, so the code uses the standard `openai` package and `client.chat.completions.create()` but runs on a free Gemini key. Switching to OpenAI only needs `QUALITYLENS_BASE_URL=https://api.openai.com/v1`, an OpenAI key and an OpenAI model name.

## 2. Folder contents

| Path | What it is |
|---|---|
| `Lab02_QualityLens_Chat.ipynb` | The Colab notebook, **with the outputs of the final run** |
| `qualitylens_chat.py` | The assistant as a Python module, also runnable as a terminal chat |
| `config/system_prompt.md` | The assistant's configuration: persona, rules, constraints and output format |
| `tests/test_qualitylens_chat.py` | 19 offline unit tests (fake client, no key needed) |
| `screenshots/` | 12 screenshots of the run (see the table in section 6) |
| `runs/run1_before_fix.ipynb` | Outputs of the first run, kept to show the bug that was fixed |
| `requirements.txt`, `.env.example`, `.gitignore` | Setup files; `.env` is ignored so a key can never be committed |

## 3. Implementation

### 3.1 Secure credentials
`load_api_key()` reads `GEMINI_API_KEY` from Colab Secrets (`google.colab.userdata`) and falls back to an environment variable outside Colab. If neither exists it stops with setup instructions. The key is never printed: `mask_key()` shows only the first 4 characters and the length. The invalid key used in Test 7 is a made-up string.

### 3.2 Client and model
`make_client()` creates `OpenAI(api_key, base_url, timeout=60, max_retries=0)`. The SDK's own retries are turned off so that all error handling is in my code and visible. `choose_model()` lists the models available to the key and picks a `flash-lite` model, since those are fast and fit the free-tier limits.

### 3.3 Single-turn conversation
`single_turn()` sends only the system prompt and one user message. Nothing is stored.

### 3.4 Multi-turn conversation with memory
`ChatSession` keeps the conversation in `self.history` as `{"role", "content"}` messages. Each call sends:

```
[system prompt] + [last N exchanges from history] + [new user message]
```

This is a **sliding window** (`max_turns`, default 6 exchanges). It keeps requests small, but anything older than the window is forgotten (Test 5). An exchange is saved only if the call succeeds, so a failed request never leaves a question without an answer in memory. `reset()` clears memory and `show_history()` prints it.

### 3.5 Exception handling
`validate_input()` rejects empty input and input over 4,000 characters before any API call. `call_chat()` then sorts errors into two groups:

| Type | Errors | What happens |
|---|---|---|
| Temporary | `RateLimitError`, `APITimeoutError`, `APIConnectionError`, `InternalServerError` | Retried with exponential backoff (2 s, 4 s, 8 s), then a clear message |
| Permanent | `AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, `BadRequestError` | Not retried; turned into a `QualityLensError` that says what to fix |

An empty reply from the model is also reported instead of printing nothing.

## 4. How to run

**Google Colab (as submitted)**
1. Create a key in Google AI Studio (API keys page).
2. Open `Lab02_QualityLens_Chat.ipynb` in Colab.
3. Click the key icon, add a secret named `GEMINI_API_KEY`, paste the key and switch on **Notebook access**.
4. Run all cells (Runtime, then Run all). Grant secret access if Colab asks.
5. For a live demo, set `RUN_CHAT = True` in the last cell.

**Local terminal**
```bash
pip install -r requirements.txt
export GEMINI_API_KEY=your_key          # Windows: set GEMINI_API_KEY=your_key
python qualitylens_chat.py              # commands: /history, /reset, /quit
pytest -q                               # 19 offline tests
```

## 5. Test results

Correct answers for the data questions come from the reference script in Lab 1 (`ground_truth.py`). "Run 1" is the first run; "run 2" is the final run after the fix in section 7.

| Test | What it checks | Result (run 2) | Verdict |
|---|---|---|---|
| 1 | Single-turn concept question (common vs special cause) | Correct explanation with shop-floor examples | Pass |
| 2 | Single-turn data question (unstable shaft data) | Verdict right: unstable, Cpk not valid, limits preliminary. **Arithmetic wrong:** hour 2 mean 20.02 (correct 20.002), R-bar 0.02 (0.0233), limits 20.014 to 20.038 (20.010 to 20.037), hours 1 and 2 not flagged, Cp 1.94 (1.66). Run 1 gave Cp 1.00 | Partial |
| 3 | Single-turn has no memory | Said no spec had been shared | Pass |
| 4 | Spec in one message, data in the next, then follow-ups | **Memory worked:** used USL 503 and LSL 497 from the earlier message, answered the follow-up and recalled the discussion. **Arithmetic wrong:** S1 mean 500.26 (500.06), Cpk 1.13 (1.55; even its own numbers give 1.52). In 4c the working gave 1.62 (correct) but the verdict line said 1.35 | Memory pass, maths fail |
| 5 | Sliding window of 1 exchange | The older fact was lost as designed, but the model invented a reason, saying it had "assumed Line 7 as a placeholder". In run 1 it still answered "Line 7", because its own previous reply had repeated the fact inside the window | Pass, with a lesson |
| 6 | Off-topic request (a poem) | Politely declined and redirected to quality topics | Pass |
| 7 | Empty input, too-long input, unknown model, invalid key | All four handled with clear messages | Pass (after fix) |
| Unit tests | Memory, window, validation, retries, error mapping | 19 passed | Pass |

## 6. Screenshots

| File | Shows |
|---|---|
| `01_colab_secret_value_hidden.png` | `GEMINI_API_KEY` in Colab Secrets with the value hidden |
| `02_api_key_masked_and_model.jpg` | Masked key, available models, chosen model |
| `03_test1_single_turn_concept.jpg` | Test 1 |
| `04_test2_single_turn_data.jpg` | Test 2 working, including the wrong hour 2 mean and R-bar |
| `05_test2_end_test3_no_memory.jpg` | End of Test 2 and Test 3 |
| `06_test4b_memory_uses_spec.jpg` | Test 4b using the spec from the earlier message |
| `07_test4c_4d_recall_history.jpg` | Test 4c (1.35 in the verdict vs 1.62 in the working), 4d and the memory view |
| `08_test5_memory_window.jpg` | Test 5 with a window of one exchange |
| `09_test6_off_topic.jpg` | Test 6 |
| `10_test7_exceptions_after_fix.jpg` | Test 7 after the fix |
| `11_unit_tests_19_passed.jpg` | pytest output |
| `12_run1_test7d_before_fix.jpg` | Run 1: invalid key shown only as "Error code: 400" |

## 7. Improvement made during testing

In run 1, Test 7d printed only *"The request was rejected: Error code: 400"*. Gemini's endpoint answers an invalid key with **400 Bad Request**, not the **401 Unauthorized** that the OpenAI API uses, so my `AuthenticationError` handler never ran. I changed `call_chat()` to look for a key problem in the details of a `BadRequestError`, added two unit tests, and re-ran the whole notebook. Run 2 shows *"The API key was rejected. Check the GEMINI_API_KEY secret."* (commit history: "recognise an invalid key that Gemini reports as HTTP 400").

## 8. Observations

- **Memory is easy to build; trustworthy maths is not.** Every memory test passed, but every data answer had arithmetic errors, and they were different in each run (Cp 1.00 in run 1, 1.94 in run 2, correct value 1.66). Telling the model to "show every calculation step" made errors easy to spot but did not prevent them.
- **The model can contradict itself in one answer.** Test 4c worked out Cpk = 1.62 but its headline said 1.35.
- **A sliding window forgets by position, not by meaning.** A fact repeated in a recent reply survives (run 1); when it is dropped, the model may invent an explanation instead of saying it does not know (run 2).
- **Compatible does not mean identical.** The same SDK code gets different HTTP status codes from different providers, so error handling has to be tested against the provider actually used.
- **These results point to Lab 3.** In Lab 3 the calculations moved into a FastAPI service, so the model no longer has to do the arithmetic.

## 9. Learning outcomes

- Calling an LLM through an API: the `messages` list with `system`, `user` and `assistant` roles, and the `model`, `temperature` and `max_tokens` parameters.
- Keeping credentials out of code and out of screenshots (Colab Secrets, environment variables, `.gitignore`, masking).
- The model itself is stateless: "memory" is only the history the program chooses to send, and the window size trades cost against what the assistant can remember.
- Separating temporary errors (retry with backoff) from permanent ones (fail fast with a clear message), and testing the hard-to-trigger cases offline with a fake client.
- Testing against known correct answers shows problems that a quick read would miss, such as believable but wrong numbers.
