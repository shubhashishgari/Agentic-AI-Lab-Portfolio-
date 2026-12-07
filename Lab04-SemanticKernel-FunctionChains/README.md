# Lab 4: Semantic Kernel Service Wrapper with Function Chains

**QualityLens shift report: an automated process quality workflow built with Microsoft Semantic Kernel**

| | |
|---|---|
| Student | Shubhashish Garimella |
| Registration number | 24215225 |
| Programme | B.Sc. Data Science and AI, VI Semester |
| Course | BDA403-6N Agentic AI, Lab 4 |
| Tools | Python 3, Semantic Kernel 1.47, pandas, NumPy, pytest |
| Cost | Free: native Python functions only, no API key or language model needed |

---

## 1. Problem statement and objectives

At the end of every shift a quality engineer has to take the measurement file, remove bad readings, check whether the process stayed stable, work out whether it is capable, and write a short report. Done by hand in a spreadsheet this takes time, and steps get skipped, especially checking stability before quoting a Cpk.

This project automates that routine as a **function chain** in Semantic Kernel:

```
load data -> clean data -> check stability -> assess capability -> write report
```

Objectives:
- Write five reusable native Python functions and register them as Semantic Kernel plugins.
- Build a service wrapper that runs any single function or any chain of functions.
- Pass the output of each function as the input of the next, and save every intermediate result.
- Validate inputs and stop a chain cleanly at the step that fails, with a message that says why.
- Test the workflow on clean data, messy data and deliberately wrong inputs.

It continues the QualityLens project from Labs 1 to 3. Lab 2 showed that a language model gets SPC arithmetic wrong, so here every calculation is plain Python and the chain is fully deterministic.

## 2. Dataset

`data/shaft_diameters.csv` is reused from Lab 3: 300 shaft diameters (100 per CNC lathe) with columns `sample_id, timestamp, machine_id, shift, operator, diameter_mm`. The specification is 25.00 ± 0.05 mm (LSL 24.95, USL 25.05).

| Machine | Behaviour built into the data |
|---|---|
| M1 | Centred, low variation: should be capable |
| M2 | Low variation but running high: off-centre |
| M3 | Tool wear makes the mean drift upward after part 60, plus one recording error (25.150) |

Test files made by `data/make_test_files.py`:

| File | Problem |
|---|---|
| `test_messy_M1.csv` | A blank, the text "n/a", a negative value and two decimal-slip typos (250.02 and 2.5011) |
| `test_wrong_column.csv` | Diameter column has the wrong name |
| `test_too_few.csv` | Only 6 readings |
| `test_constant.csv` | 30 identical readings (no variation) |

## 3. Installation and execution

```bash
cd Lab04-SemanticKernel-FunctionChains
pip install -r requirements.txt

python main.py                 # all demos and error cases; results go to outputs/
python main.py --list          # functions registered in the kernel
python main.py --machine M3    # full chain for one machine
python main.py --machine M1 --file data/test_messy_M1.csv
pytest -q                      # 19 tests
```

The screenshots were taken from a run in Google Colab (Python 3.13, semantic-kernel 1.47.0). The same commands work in a VS Code terminal.

## 4. Project structure

| Path | Contents |
|---|---|
| `main.py` | Runs the demos: single functions, chains, fleet table, messy data, manual vs chain, error cases |
| `service_wrapper.py` | `QualityWorkflowService`, `ChainStep`, `ChainResult`, `WorkflowError` |
| `plugins/data_plugin.py` | `DataPlugin`: `load_measurements`, `clean_measurements` |
| `plugins/spc_plugin.py` | `SPCPlugin`: `check_stability`, `assess_capability` |
| `plugins/report_plugin.py` | `ReportPlugin`: `write_report` |
| `plugins/common.py` | Constants, JSON helpers, `PluginInputError` |
| `tests/test_workflow.py` | 19 pytest tests |
| `data/` | Dataset and test files |
| `outputs/` | Every intermediate and final result from the run (see section 8) |
| `screenshots/` | 8 screenshots of the Colab run |
| `reflection.md` | Learning reflection |

## 5. The functions

Each function is a method on a plugin class, decorated with `@kernel_function(name=..., description=...)` and registered with `kernel.add_plugin(...)`. Parameters use `Annotated[type, "description"]`, so Semantic Kernel knows each parameter's type and meaning (visible with `python main.py --list`).

| Function | Input | What it does | Output (JSON) |
|---|---|---|---|
| `data.load_measurements` | `file_path`, `machine_id` | Checks the file exists, is a CSV and has the required columns; selects one machine. Reads values as text so bad values reach the cleaning step instead of silently becoming NaN | `stage: loaded`, raw records |
| `data.clean_measurements` | `dataset_json`, `lsl`, `usl` | Removes missing or non-numeric values, zero or negative values, and gross errors (more than one tolerance width from the median). Logs each removal with its reason | `stage: cleaned`, clean values, removal log, spec |
| `spc.check_stability` | `clean_json` | Individuals and Moving Range (I-MR) chart: centre line, control limits from MR-bar / d2, and three run rules (point outside limits, 8 in a row on one side, 6 in a row trending) | `stage: stability_checked`, limits, signals, `in_control` |
| `spc.assess_capability` | `stability_json` | Cp and Cpk using the spec carried forward from the cleaning step. **Cpk is withheld if the process is unstable** | `stage: capability_assessed`, Cp, Cpk, verdict |
| `report.write_report` | `capability_json` | Markdown report with verdict, cleaning log, signals, capability and rule-based recommended actions | Markdown text |

## 6. Function chain and data flow

```mermaid
flowchart LR
    A[CSV file + machine ID] --> L[data.load_measurements]
    L -- "stage: loaded<br/>raw records" --> C[data.clean_measurements]
    S1[LSL, USL] --> C
    C -- "stage: cleaned<br/>values + removal log + spec" --> ST[spc.check_stability]
    ST -- "stage: stability_checked<br/>+ limits, signals" --> CA[spc.assess_capability]
    CA -- "stage: capability_assessed<br/>+ Cp, Cpk, verdict" --> R[report.write_report]
    R --> MD[Markdown report]
    L & C & ST & CA & R -. saved .-> O[(outputs/run_name/)]
```

How data moves between functions:
- Every function takes a JSON string and returns a JSON string. Each step **adds its own section and carries the earlier ones forward**, so the output of one step is a complete input for the next. For example, `assess_capability` reads the spec limits that `clean_measurements` put into the data, so they only have to be given once.
- Each output has a `stage` field. A function checks it received the stage it expects, so steps run in the wrong order fail with "Check the order of the function chain" instead of a confusing error later.
- The test `test_full_chain_passes_output_forward_and_saves_each_step` confirms that the stability section saved after step 3 is exactly what step 4 received and built on.

## 7. The service wrapper

`QualityWorkflowService` in `service_wrapper.py`:

| Method | Purpose |
|---|---|
| `__init__` | Creates the `Kernel` and registers the `data`, `spc` and `report` plugins |
| `list_functions()` | Lists every registered function with its parameters, read from the kernel's metadata |
| `run_function(plugin, function, **kwargs)` | Calls one function through `kernel.invoke()` and returns its value |
| `run_chain(name, steps)` | Runs a list of `ChainStep`s in order, passing each output into the next step's `input_name` argument; prints a one-line summary per step with timing; saves each output to `outputs/<name>/<n>_<function>.json` and a `chain_log.json`; stops at the first failure |
| `quality_chain(...)` | Builds the standard five-step chain |
| `quality_report(...)` | Runs that chain for one machine |
| `fleet_summary(...)` | Runs the chain up to capability for several machines and returns one comparison table |

**Error handling.** Semantic Kernel wraps an exception raised inside a function in a `KernelInvokeException`. The wrapper follows the chain of causes back to the original error, so the user sees, for example, *"spc.check_stability failed: PluginInputError: Only 6 clean measurements; at least 10 are needed for control limits"*. Unknown functions are reported with the list of available ones.

## 8. Sample inputs and outputs

**Fleet summary** (`outputs/fleet_summary.csv`), the same chain run for three machines:

| Machine | Clean | Removed | Stable | Signals | Mean (mm) | Cp | Cpk | Verdict |
|---|---|---|---|---|---|---|---|---|
| M1 | 100 | 0 | yes | 0 | 24.9999 | 1.72 | 1.72 | Capable |
| M2 | 100 | 0 | yes | 0 | 25.0249 | 1.52 | 0.76 | Not capable (off-centre) |
| M3 | 99 | 1 | no | 8 | 25.0057 | 1.53 | withheld | Not assessed: unstable |

The chain found what was built into the data: M1 capable; M2 with a good spread but running 0.025 mm high (re-centre); M3 drifting (Rule 3 trend, Rule 1 points late in the run), with the 25.150 recording error removed in cleaning before it could distort the limits.

**Messy file:** 40 rows in, 35 kept. The cleaning log names each of the 5 bad rows and why it was removed (see `outputs/report_messy_M1/`).

**Saved results:** each run folder in `outputs/` holds the five step outputs and a `chain_log.json`. Final reports are in `outputs/report_M1/5_write_report.md` and the same path for M2, M3 and the messy file. `outputs/colab_run_log.txt` is the full console output of the run in the screenshots.

## 9. Testing results

| Test | Result |
|---|---|
| Each function run on its own (Demo 1) | All five work independently |
| Full chain, M1, M2, M3 (Demo 2) | Completed, verdicts as expected |
| Messy data (Demo 4) | 5 bad values removed with correct reasons, chain completed |
| Manual calls vs chain (Demo 5) | Identical final report; chain about 3 ms slower because of kernel creation, but logs and saves every step |
| Missing file | Stopped at `data.load_measurements`: file not found |
| Wrong column name | Stopped at `data.load_measurements`: lists the missing and found columns |
| Machine not in file | Stopped at `data.load_measurements`: lists available machines |
| Only 6 readings | Stopped at `spc.check_stability`: at least 10 needed |
| No variation | Stopped at `spc.check_stability`: no variation to analyse |
| LSL above USL | Stopped at `data.clean_measurements` |
| Unknown function | Reported with the list of available functions |
| Steps in the wrong order | Stopped at `spc.check_stability`: "Check the order of the function chain" |
| pytest | **19 passed** |

Screenshots:

| File | Shows |
|---|---|
| `01_setup_and_registered_functions.jpg` | Install, versions and the five registered functions |
| `02_individual_functions_and_chains_M1_M2.jpg` | Demo 1 and the chains for M1 and M2 |
| `03_chain_M3_and_report.jpg` | M3 chain and its report |
| `04_M3_actions_and_fleet_chains.jpg` | M3 recommended actions and the fleet chains |
| `05_fleet_summary_table.jpg` | Fleet table and messy-data chain |
| `06_messy_data_manual_vs_chain_errors.jpg` | Cleaning log, manual vs chain, error cases |
| `07_single_chain_from_command_line_M2.jpg` | `python main.py --machine M2` |
| `08_pytest_19_passed.jpg` | Test results |

## 10. Limitations and improvements

Improvements made while building:
- Semantic Kernel printed a full error log for every failed function, which buried the useful message. The wrapper now silences the library's logger and reports the root cause itself.
- Error messages first showed full machine paths; `main.py` now runs from its own folder so messages and saved logs use short relative paths.
- The one-line step summary repeated the stability numbers in the capability step; each step now shows only what it added.

Known limitations:
- **Control limits come from the whole run.** For M3 the drift pulls the centre line up, so Rule 2 also flags points before the drift starts (M3-044). A better approach is to set limits from a stable baseline period first; Lab 3's API uses revised limits for this reason.
- **The gross-error rule is a heuristic.** "More than one tolerance width from the median" catches typos well but could remove genuine parts if a process were badly off target.
- **JSON between steps** makes every step easy to inspect and save, but for large files passing a file path would be cheaper.
- **The report is rule-based.** A local model through Ollama could write a more natural summary from the same JSON, but this was left out to keep the results deterministic and free.

Possible extension: expose `quality_report` as an endpoint in the Lab 3 FastAPI service, so the chain runs from a web request.

## 11. Learning outcomes

- Semantic Kernel organises functions as plugins and calls them by name through one `Kernel`, with typed, described parameters.
- A function chain works best when each step's output is self-describing (the `stage` field) and carries everything the next step needs.
- A service wrapper is the right place for cross-cutting work: logging, saving intermediate results, timing and turning library errors into clear messages.
- Validation belongs at the step that understands the problem: the loader checks files and columns, the cleaner checks values, the SPC step checks there is enough variation.
- Deterministic code is the right tool for calculations; a language model, if added, should write the narrative, not do the maths.
