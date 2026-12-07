"""
QualityWorkflowService: a service wrapper around a Semantic Kernel instance.

The wrapper
- creates the Kernel and registers the three plugins (data, spc, report),
- runs any single function by name,
- runs a function chain, passing each output into the next function,
- prints and saves every intermediate result,
- turns errors into one clear WorkflowError that names the failed step.
"""
import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from semantic_kernel import Kernel
from semantic_kernel.exceptions import KernelFunctionNotFoundError, KernelPluginNotFoundError
from semantic_kernel.functions import KernelArguments

from plugins.data_plugin import DataPlugin
from plugins.report_plugin import ReportPlugin
from plugins.spc_plugin import SPCPlugin

# Semantic Kernel logs a full error for every failed function; our wrapper reports
# errors itself, so keep the library quiet unless something unexpected happens.
logging.getLogger("semantic_kernel").setLevel(logging.CRITICAL)


class WorkflowError(Exception):
    """A user-facing error raised by the service wrapper."""


@dataclass
class ChainStep:
    """One step in a function chain.

    plugin, function: which kernel function to call
    input_name:       the argument that receives the previous step's output
                      (None for the first step)
    args:             any fixed arguments for this step
    """
    plugin: str
    function: str
    input_name: str | None = None
    args: dict = field(default_factory=dict)

    @property
    def label(self):
        return f"{self.plugin}.{self.function}"


@dataclass
class ChainResult:
    name: str
    status: str                      # "completed" or "failed"
    steps: list = field(default_factory=list)
    output: str | None = None
    error: str | None = None
    failed_step: str | None = None
    seconds: float = 0.0


def root_cause(err):
    """Semantic Kernel wraps errors from our functions; return the original message."""
    while err.__cause__ is not None:
        err = err.__cause__
    return f"{type(err).__name__}: {err}"


def preview(text, width=110):
    """One-line summary of a step's output for the console."""
    try:
        data = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        first = str(text).strip().splitlines()[0] if str(text).strip() else ""
        return first[:width]
    keys = {k: v for k, v in data.items() if k not in ("records", "values", "sample_ids", "removed")}
    if "capability" in data:
        c = data["capability"]
        return f"stage={data['stage']} Cp={c['cp']} Cpk={c['cpk']} verdict='{c['verdict']}'"
    if "stability" in data:
        s = data["stability"]
        return (f"stage={data['stage']} n={s['n']} limits=[{s['lcl']}, {s['ucl']}] "
                f"in_control={s['in_control']} signals={len(s['signals'])}")
    if data.get("stage") == "cleaned":
        return f"stage=cleaned n_raw={data['n_raw']} n_clean={data['n_clean']} removed={len(data['removed'])}"
    return str(keys)[:width]


class QualityWorkflowService:
    """Service wrapper that organises and runs the QualityLens functions."""

    def __init__(self, output_dir="outputs", verbose=True):
        self.kernel = Kernel()
        self.kernel.add_plugin(DataPlugin(), plugin_name="data")
        self.kernel.add_plugin(SPCPlugin(), plugin_name="spc")
        self.kernel.add_plugin(ReportPlugin(), plugin_name="report")
        self.output_dir = Path(output_dir)
        self.verbose = verbose

    def _say(self, text=""):
        if self.verbose:
            print(text)

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def list_functions(self):
        """Every registered function with its parameters, read from the kernel."""
        rows = []
        for plugin_name, plugin in self.kernel.plugins.items():
            for fn_name, fn in plugin.functions.items():
                params = ", ".join(f"{p.name}: {p.type_}" for p in fn.metadata.parameters)
                rows.append({"function": f"{plugin_name}.{fn_name}", "parameters": params,
                             "description": fn.metadata.description})
        return rows

    # ------------------------------------------------------------------
    # Run one function
    # ------------------------------------------------------------------
    async def run_function(self, plugin, function, **kwargs):
        """Invoke one kernel function and return its value (a string)."""
        try:
            result = await self.kernel.invoke(plugin_name=plugin, function_name=function,
                                              arguments=KernelArguments(**kwargs))
        except (KernelFunctionNotFoundError, KernelPluginNotFoundError) as err:
            names = ", ".join(r["function"] for r in self.list_functions())
            raise WorkflowError(f"Unknown function '{plugin}.{function}'. Available: {names}.") from err
        except Exception as err:
            raise WorkflowError(f"{plugin}.{function} failed: {root_cause(err)}") from err
        return result.value

    # ------------------------------------------------------------------
    # Run a chain
    # ------------------------------------------------------------------
    async def run_chain(self, name, steps, save=True):
        """Run steps in order. Each step's output becomes the input of the next step.

        Every intermediate output is printed (one line) and saved to
        outputs/<name>/<n>_<function>.json so the data flow can be inspected.
        The chain stops at the first failure and records which step failed.
        """
        if not steps:
            raise WorkflowError("A chain needs at least one step.")
        run_dir = self.output_dir / name
        if save:
            run_dir.mkdir(parents=True, exist_ok=True)

        result = ChainResult(name=name, status="running")
        previous, start = None, time.perf_counter()
        self._say(f"\n=== Chain '{name}': {' -> '.join(s.label for s in steps)} ===")

        for n, step in enumerate(steps, 1):
            args = dict(step.args)
            if step.input_name:
                if previous is None:
                    raise WorkflowError(f"Step {n} ({step.label}) needs input but no earlier step produced any.")
                args[step.input_name] = previous
            t0 = time.perf_counter()
            try:
                previous = await self.run_function(step.plugin, step.function, **args)
            except WorkflowError as err:
                result.status, result.error, result.failed_step = "failed", str(err), step.label
                self._say(f"  [{n}] {step.label:<24} FAILED  {err}")
                break
            ms = (time.perf_counter() - t0) * 1000
            ext = "md" if step.plugin == "report" else "json"
            if save:
                (run_dir / f"{n}_{step.function}.{ext}").write_text(previous, encoding="utf-8")
            result.steps.append({"step": n, "function": step.label, "ms": round(ms, 2),
                                 "output_chars": len(previous)})
            self._say(f"  [{n}] {step.label:<24} ok ({ms:6.1f} ms)  {preview(previous)}")
        else:
            result.status, result.output = "completed", previous

        result.seconds = round(time.perf_counter() - start, 4)
        if save:
            log = {k: v for k, v in result.__dict__.items() if k != "output"}
            (run_dir / "chain_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
        self._say(f"  -> {result.status} in {result.seconds:.3f} s"
                  + (f" (failed at {result.failed_step})" if result.failed_step else ""))
        return result

    # ------------------------------------------------------------------
    # Ready-made workflows
    # ------------------------------------------------------------------
    @staticmethod
    def quality_chain(file_path, machine_id, lsl=24.95, usl=25.05):
        """The main five-step chain: load -> clean -> stability -> capability -> report."""
        return [
            ChainStep("data", "load_measurements", args={"file_path": str(file_path), "machine_id": machine_id}),
            ChainStep("data", "clean_measurements", input_name="dataset_json", args={"lsl": lsl, "usl": usl}),
            ChainStep("spc", "check_stability", input_name="clean_json"),
            ChainStep("spc", "assess_capability", input_name="stability_json"),
            ChainStep("report", "write_report", input_name="capability_json"),
        ]

    async def quality_report(self, file_path, machine_id, lsl=24.95, usl=25.05, name=None):
        name = name or f"report_{machine_id}"
        return await self.run_chain(name, self.quality_chain(file_path, machine_id, lsl, usl))

    async def fleet_summary(self, file_path, machine_ids, lsl=24.95, usl=25.05):
        """Run the chain up to capability for each machine and compare them in one table."""
        rows = []
        for m in machine_ids:
            steps = self.quality_chain(file_path, m, lsl, usl)[:4]   # stop before the report
            res = await self.run_chain(f"fleet_{m}", steps)
            if res.status != "completed":
                rows.append({"machine": m, "status": "failed", "error": res.error})
                continue
            d = json.loads(res.output)
            st, cap = d["stability"], d["capability"]
            rows.append({"machine": m, "n_clean": d["n_clean"], "removed": len(d["removed"]),
                         "in_control": st["in_control"], "signals": len(st["signals"]),
                         "mean": cap["mean"], "cp": cap["cp"], "cpk": cap["cpk"], "verdict": cap["verdict"]})
        return rows


def run(coro):
    """Run an async call from normal (non-async) code."""
    return asyncio.run(coro)
