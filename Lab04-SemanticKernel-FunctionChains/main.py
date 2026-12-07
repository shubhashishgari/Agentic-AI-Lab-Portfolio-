"""
Lab 4: QualityLens workflow with Semantic Kernel function chains.

Usage
  python main.py                      run every demo and test case (writes to outputs/)
  python main.py --list               list the registered kernel functions
  python main.py --machine M3         run the full chain for one machine
  python main.py --machine M1 --file data/test_messy_M1.csv
"""
import argparse
import asyncio
import csv
import json
import os
import time
from pathlib import Path

from plugins.data_plugin import DataPlugin
from plugins.report_plugin import ReportPlugin
from plugins.spc_plugin import SPCPlugin
from service_wrapper import ChainStep, QualityWorkflowService, WorkflowError

# Work from this folder so that file paths in messages and outputs stay short and relative.
os.chdir(Path(__file__).resolve().parent)
HERE = Path(".")
DATA = HERE / "data" / "shaft_diameters.csv"
LSL, USL = 24.95, 25.05


def heading(text):
    print("\n" + "=" * 78 + f"\n{text}\n" + "=" * 78)


def show_functions(service):
    heading("Registered Semantic Kernel functions")
    for row in service.list_functions():
        print(f"- {row['function']}({row['parameters']})\n    {row['description']}")


async def demo_individual(service):
    heading("Demo 1: running each function on its own (machine M1)")
    loaded = await service.run_function("data", "load_measurements", file_path=str(DATA), machine_id="M1")
    d = json.loads(loaded)
    print(f"load_measurements  -> {d['n_rows']} records, first: {d['records'][0]}")

    cleaned = await service.run_function("data", "clean_measurements", dataset_json=loaded, lsl=LSL, usl=USL)
    d = json.loads(cleaned)
    print(f"clean_measurements -> {d['n_clean']} clean values, {len(d['removed'])} removed")

    stable = await service.run_function("spc", "check_stability", clean_json=cleaned)
    s = json.loads(stable)["stability"]
    print(f"check_stability    -> centre {s['centre_line']}, limits {s['lcl']} to {s['ucl']}, "
          f"in control: {s['in_control']}")

    capable = await service.run_function("spc", "assess_capability", stability_json=stable)
    c = json.loads(capable)["capability"]
    print(f"assess_capability  -> Cp {c['cp']}, Cpk {c['cpk']}, verdict: {c['verdict']}")

    report = await service.run_function("report", "write_report", capability_json=capable)
    print(f"write_report       -> {len(report.splitlines())} lines of Markdown")


async def demo_chains(service):
    heading("Demo 2: the full five-step chain for each machine")
    for m in ("M1", "M2", "M3"):
        res = await service.quality_report(DATA, m)
        if m == "M3":
            print("\nFinal output of the M3 chain (outputs/report_M3/5_write_report.md):\n")
            print(res.output)


async def demo_fleet(service):
    heading("Demo 3: fleet summary (same chain, three machines, one table)")
    rows = await service.fleet_summary(DATA, ["M1", "M2", "M3"])
    print(f"\n{'machine':<8}{'clean':>6}{'removed':>8}{'stable':>8}{'signals':>8}{'mean':>10}{'Cp':>6}{'Cpk':>7}  verdict")
    for r in rows:
        cpk = "-" if r["cpk"] is None else f"{r['cpk']:.2f}"
        print(f"{r['machine']:<8}{r['n_clean']:>6}{r['removed']:>8}{str(r['in_control']):>8}{r['signals']:>8}"
              f"{r['mean']:>10.4f}{r['cp']:>6.2f}{cpk:>7}  {r['verdict']}")
    out = service.output_dir / "fleet_summary.csv"
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nSaved {out}")


async def demo_messy(service):
    heading("Demo 4: a messy file (blank, text, negative and two typing errors)")
    res = await service.quality_report(HERE / "data" / "test_messy_M1.csv", "M1", name="report_messy_M1")
    removed = json.loads((service.output_dir / "report_messy_M1" / "2_clean_measurements.json").read_text())["removed"]
    print("\nCleaning log:")
    for r in removed:
        print(f"  {r['sample_id']}: {r['raw_value']!r:<10} {r['reason']}")


async def demo_manual_vs_chain(service):
    heading("Demo 5: manual execution vs the automated chain (machine M3)")
    t0 = time.perf_counter()
    # Manual: call each Python method directly and pass every result on by hand
    data, spc, report = DataPlugin(), SPCPlugin(), ReportPlugin()
    step1 = data.load_measurements(str(DATA), "M3")
    step2 = data.clean_measurements(step1, LSL, USL)
    step3 = spc.check_stability(step2)
    step4 = spc.assess_capability(step3)
    manual = report.write_report(step4)
    manual_ms = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    quiet = QualityWorkflowService(output_dir=service.output_dir / "tmp_compare", verbose=False)
    chain = await quiet.run_chain("compare", quiet.quality_chain(DATA, "M3"), save=False)
    chain_ms = (time.perf_counter() - t0) * 1000

    print(f"Manual (5 direct calls, results passed by hand): {manual_ms:7.1f} ms")
    print(f"Chain  (Semantic Kernel, one run_chain call):    {chain_ms:7.1f} ms (includes creating the kernel)")
    print(f"Same final report: {manual == chain.output}")
    print("The chain adds a little overhead but saves every intermediate result, logs timing per step "
          "and stops cleanly at the failing step, which the manual version does not.")


async def demo_errors(service):
    heading("Demo 6: missing, incorrect and unexpected inputs")
    d = HERE / "data"
    cases = [
        ("File does not exist", service.quality_chain(d / "no_such_file.csv", "M1")),
        ("Wrong column name", service.quality_chain(d / "test_wrong_column.csv", "M1")),
        ("Machine not in file", service.quality_chain(DATA, "M9")),
        ("Only 6 readings", service.quality_chain(d / "test_too_few.csv", "M2")),
        ("No variation at all", service.quality_chain(d / "test_constant.csv", "M1")),
        ("LSL above USL", service.quality_chain(DATA, "M1", lsl=25.05, usl=24.95)),
        ("Unknown function", [ChainStep("data", "load_measurements", args={"file_path": str(DATA), "machine_id": "M1"}),
                              ChainStep("spc", "predict_future", input_name="clean_json")]),
        ("Steps in the wrong order", [ChainStep("data", "load_measurements", args={"file_path": str(DATA), "machine_id": "M1"}),
                                      ChainStep("spc", "check_stability", input_name="clean_json")]),
    ]
    quiet = QualityWorkflowService(output_dir=service.output_dir / "error_cases", verbose=False)
    for i, (label, steps) in enumerate(cases, 1):
        res = await quiet.run_chain(f"case_{i}", steps)
        print(f"{i}. {label:<26} -> {res.status} at {res.failed_step}\n   {res.error}")


async def main_all():
    service = QualityWorkflowService(output_dir=HERE / "outputs")
    show_functions(service)
    await demo_individual(service)
    await demo_chains(service)
    await demo_fleet(service)
    await demo_messy(service)
    await demo_manual_vs_chain(service)
    await demo_errors(service)
    heading("Done. Intermediate and final results are in outputs/")


async def main_one(machine, file_path):
    service = QualityWorkflowService(output_dir=HERE / "outputs")
    res = await service.quality_report(file_path, machine, name=f"cli_{machine}")
    print("\n" + (res.output or f"Chain failed at {res.failed_step}: {res.error}"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="QualityLens Semantic Kernel workflow")
    parser.add_argument("--list", action="store_true", help="list registered functions")
    parser.add_argument("--machine", help="run the full chain for one machine (M1, M2, M3)")
    parser.add_argument("--file", default=str(DATA), help="CSV file to use with --machine")
    a = parser.parse_args()
    try:
        if a.list:
            show_functions(QualityWorkflowService())
        elif a.machine:
            asyncio.run(main_one(a.machine, a.file))
        else:
            asyncio.run(main_all())
    except WorkflowError as err:
        print(f"[error] {err}")
