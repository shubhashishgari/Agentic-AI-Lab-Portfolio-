# LCA Activity 2: Build Your Own Intelligent AI Agent Using a Free API

**QualityLens Data Analysis Agent: function calling on Groq and Semantic Kernel**

| | |
|---|---|
| Student | Shubhashish Garimella |
| Registration number | 24215225 |
| Class | B.Sc. Data Science and Artificial Intelligence, VI Semester |
| Course | BDA403-6N Agentic AI (CO2) |
| Platform | Google Colab, Groq Cloud (free tier), GitHub |
| Model | `openai/gpt-oss-120b` on Groq, through the OpenAI Python SDK |
| Notebook | [`LCA2_QualityLens_Agent.ipynb`](LCA2_QualityLens_Agent.ipynb) (with outputs of the final run) |
| PDF report | [`report/24215225_Shubhashish_Garimella_LCA_Activity2.pdf`](report/24215225_Shubhashish_Garimella_LCA_Activity2.pdf) |

---

## 1. Application and objective

I chose the **Data Analysis Agent** and applied it to shop-floor quality data, continuing my QualityLens project. A quality engineer types a question in plain English with some measurements, for example *"These are 12 shaft diameters... what is the average and how many are out of spec?"*. The agent decides which Python functions to call, our code runs them, and the model explains the real results.

This matters because in my Lab 2 a language model did the SPC arithmetic itself and got the numbers wrong. Here the model only chooses the tools; every number comes from Python.

## 2. Architecture

![Architecture](architecture.png)

**Part A, the function-calling agent:** `run_agent()` sends the question and four JSON schemas to Groq. If the model returns `tool_calls`, `execute_tool()` checks the function name and the JSON arguments, runs the native function and sends the result back as a `tool` message. This repeats until the model writes a final answer (at most 5 rounds).

**Part B, the Semantic Kernel report:** the same four functions are registered as the `stats` plugin and run with `kernel.invoke()`. A semantic function `report.interpret_results` (a prompt template running on Groq) turns the numbers into a short interpretation, and `build_report()` combines the exact numbers with that interpretation.

## 3. Native functions and JSON schemas

| Function | Parameters | Returns | Validation |
|---|---|---|---|
| `calculate_mean` | `values: number[]` | n, mean | non-empty list; every item a finite number |
| `calculate_median` | `values: number[]` | n, median | same |
| `calculate_standard_deviation` | `values: number[]`, `sample: bool = true` | n, std_dev, type | at least 2 values |
| `count_out_of_spec` | `values: number[]`, `lsl: number`, `usl: number` | counts below and above, %, the out-of-spec values | LSL must be smaller than USL |

Each function has a JSON schema with a name, a description and typed parameters (section 3 of the notebook). The model never sees the Python code, only these schemas.

**Error handling:**
- Inside tools: a bad value, a wrong argument name or invalid JSON becomes `{"error": "..."}` and is sent back to the model, so the agent explains the problem instead of crashing.
- API calls: rate limits, timeouts, connection and server errors are retried with backoff (2 s, 4 s, 8 s). An invalid key gives a clear message. Groq's `tool_use_failed` (400) is caught and reported.
- If a reply is cut off by the token limit, a warning is printed (added after run 1, see section 6).

## 4. How to run

1. Create a free key at console.groq.com/keys.
2. Open `LCA2_QualityLens_Agent.ipynb` in Google Colab.
3. Add a Colab secret named `GROQ_API_KEY` and switch on Notebook access. The key is never written in the code or printed (only the first 4 characters are shown).
4. Runtime, then Run all.

## 5. Test results (Activity 5)

Reference values for the 12 readings, from the native functions: mean 25.007, median 25.003, standard deviation 0.01918, one reading (25.058) out of the 24.95 to 25.05 mm spec.

| # | Scenario | What the agent did | Result |
|---|---|---|---|
| Sample | Average and out-of-spec count | Called `calculate_mean` and `count_out_of_spec`; answered 25.007 mm and 1 shaft (25.058) | Correct |
| 1 | Single function (median of 5 values) | Called only `calculate_median`; answered 25.004 | Correct |
| 2 | Multiple functions (mean, median, std dev, out of spec) | Called all four tools in one round; every number matched the reference | Correct |
| 3 | Invalid numbers ("twenty-five", "abc") | Called no tool; asked for the values as numbers | Handled, but the model filtered the input itself, so the tool's own validation was not exercised on this path |
| 4 | Missing information (no data) | Called no tool; asked for the measurements and the spec limits | Correct |
| 5 | Outside its function (train ticket) | Declined and said it only analyses measurement data | Correct |
| Extra | Spec limits reversed (LSL 25.05, USL 24.95) | Noticed before calling a tool and asked whether LSL 24.95 and USL 25.05 were meant | Correct |
| Extra | Same question as Test 2 with **no tools** | This reasoning model got the numbers right on its own (std dev given as about 0.019) | See observations |
| Extra | Invalid API key | Reported "The Groq API key was rejected" | Handled |
| SK | `kernel.invoke()` with "abc" in the values | `ValueError: 'abc' is not a number` reported cleanly | Handled |

The free tier returned `RateLimitError` several times during the runs; the retry logic recovered each time (visible in the outputs).

## 6. Improvement made during testing

**Run 1** (kept as [`runs/run1_before_fix.ipynb`](runs/run1_before_fix.ipynb)) exposed a problem. Groq gave me `openai/gpt-oss-120b`, a *reasoning* model whose hidden reasoning tokens count towards `max_tokens`. With limits of 700 (chat) and 250 (semantic function):
- the semantic interpretation stopped mid-sentence ("the standard deviation is"),
- the no-tools comparison returned an empty reply.

I raised the limits to 2000 and 1500 and added a warning when `finish_reason == "length"`. Run 2, in the submitted notebook, completed both.

## 7. Observations and areas for improvement

- **Tool selection was accurate.** In every test the model picked exactly the tools the question needed: one for Test 1, all four for Test 2, none when data was missing or the request was off-topic.
- **The model validates before calling.** For bad numbers and reversed limits it asked the user instead of calling a tool, so my tool validation was never reached through the agent. That is good behaviour, but it means the tools' own checks are tested directly rather than through the agent.
- **The no-tools comparison did not fail this time.** Unlike the smaller Gemini model in Lab 2, this reasoning model computed the statistics correctly without tools. Function calling still matters: the numbers come with a trace showing which function produced them, they do not depend on which model Groq serves, and they stay correct for large datasets where mental arithmetic breaks down.
- **The semantic function added its own number.** It worked out a ±3σ spread of about ±0.057 mm, which is correct (3 × 0.01918) but was not given to it. A better design would compute Cp in a native function and pass it in, so the prompt only explains numbers.
- **Improvements:** add a native `calculate_cp_cpk` function; let tools accept raw text so validation happens in code; cache results to reduce rate-limit hits; pin the model name for reproducible runs.

## 8. Critical thinking and reflection (Activity 6)

**How does your AI agent differ from a conventional chatbot?**
A chatbot only produces text from what it learned. My agent can act: it chooses functions, my code runs them on the user's actual data, and the answer is built from those results. It also follows rules, such as asking for data when none is given and refusing off-topic requests.

**How does the LLM identify the appropriate function?**
It reads the user's question next to the name, description and parameter schema of each tool, and picks the ones whose descriptions match what is being asked. It then fills in the arguments as JSON that fits the schema. Clear descriptions matter: "Count how many measurements fall outside the specification limits" is what links "how many are out of spec" to `count_out_of_spec`.

**Does the LLM execute Python functions directly?**
No. It only returns a request: a function name and JSON arguments. My `execute_tool()` runs the Python function in Colab and sends the result back. The model never runs code and never sees the code.

**What happens when an incorrect function is selected?**
If the name does not exist, `execute_tool()` returns an error listing the available functions, and the model can try again. If a real but wrong function is chosen, it runs and returns a correct answer to the wrong question, which the model may then present. That is the bigger risk, so tool descriptions should be specific and the trace of tool calls should be shown to the user, as my notebook does.

**How does Semantic Kernel improve code reusability?**
The same functions are registered once as a plugin and can be called by name through `kernel.invoke()` from any part of the program, combined with prompt functions, or offered to a model as tools, without rewriting them. In this activity I reused my four statistics functions in both the agent and the Semantic Kernel report.

**What is the difference between native and semantic functions?**
A native function is ordinary Python code: deterministic, exact, and runnable without an API key. A semantic function is a prompt template sent to a language model: good for explaining and writing, but its output varies and needs an AI service. In my report, native functions produce the numbers and the semantic function explains them.

**How can your agent be made more reliable?**
Compute every number in code, including derived ones such as Cp; pin the model version; keep the tool trace visible; add tests that run the agent loop with a fake client; keep retries and token-limit checks; and validate tool arguments in code even when the model already checks them.

**What limitations did you observe while using the free API?**
Rate limits appeared several times in a short run, so retries were essential. I could not choose exactly which models were available, and the one selected was a reasoning model that needed much higher token limits than I expected. Replies also varied between runs, so outputs should be checked against known values.
