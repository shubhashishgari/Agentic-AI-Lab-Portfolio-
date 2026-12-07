"""Tests for the QualityLens plugins and the Semantic Kernel service wrapper.

Run from the Lab04 folder:  pytest -q
"""
import asyncio
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from plugins.common import PluginInputError, to_json  # noqa: E402
from plugins.data_plugin import DataPlugin  # noqa: E402
from plugins.spc_plugin import SPCPlugin, find_signals  # noqa: E402
from service_wrapper import ChainStep, QualityWorkflowService, WorkflowError  # noqa: E402

DATA = ROOT / "data" / "shaft_diameters.csv"
LSL, USL = 24.95, 25.05


def cleaned(values, lsl=LSL, usl=USL):
    """Build a 'cleaned' JSON payload directly, to test the SPC step on known numbers."""
    return to_json({"stage": "cleaned", "source": "test", "machine_id": "T", "spec": {"lsl": lsl, "usl": usl},
                    "n_raw": len(values), "n_clean": len(values), "removed": [],
                    "sample_ids": [f"T-{i}" for i in range(len(values))], "values": list(values)})


@pytest.fixture
def service(tmp_path):
    return QualityWorkflowService(output_dir=tmp_path, verbose=False)


# ---------------------------------------------------------------- individual functions
def test_load_filters_one_machine():
    out = json.loads(DataPlugin().load_measurements(str(DATA), "m2"))
    assert out["machine_id"] == "M2" and out["n_rows"] == 100


def test_clean_removes_bad_values_with_reasons():
    loaded = DataPlugin().load_measurements(str(ROOT / "data" / "test_messy_M1.csv"), "M1")
    out = json.loads(DataPlugin().clean_measurements(loaded, LSL, USL))
    reasons = [r["reason"].split(":")[0] for r in out["removed"]]
    assert out["n_clean"] == 35
    assert reasons.count("missing or not a number") == 2
    assert reasons.count("impossible value (zero or negative)") == 1
    assert reasons.count("gross error") == 2


def test_clean_keeps_drift_but_removes_recording_error():
    loaded = DataPlugin().load_measurements(str(DATA), "M3")
    out = json.loads(DataPlugin().clean_measurements(loaded, LSL, USL))
    assert [r["sample_id"] for r in out["removed"]] == ["M3-046"]   # the 25.150 recording error only


def test_stability_limits_match_hand_calculation():
    x = [10.0, 10.2, 9.9, 10.1, 10.0, 9.8, 10.1, 10.0, 9.9, 10.2]
    out = json.loads(SPCPlugin().check_stability(cleaned(x, 9, 11)))["stability"]
    mr_bar = np.mean(np.abs(np.diff(x)))
    assert out["centre_line"] == pytest.approx(np.mean(x), abs=1e-5)
    assert out["ucl"] == pytest.approx(np.mean(x) + 3 * mr_bar / 1.128, abs=1e-5)
    assert out["in_control"] and out["preliminary"]


def test_rules_detect_point_shift_and_trend():
    x = np.zeros(30)
    x[5] = 10                                   # rule 1
    assert any(s["rule"].startswith("Rule 1") for s in find_signals(x, 0, 3, -3))
    shift = np.array([0.5] * 8)                 # 8 above centre
    assert any(s["rule"].startswith("Rule 2") for s in find_signals(shift, 0, 3, -3))
    trend = np.arange(6, dtype=float) / 10      # 6 increasing
    assert any(s["rule"].startswith("Rule 3") for s in find_signals(trend, 1, 3, -3))


def test_cpk_withheld_when_unstable():
    x = list(np.linspace(24.99, 25.04, 30))      # steady drift
    stab = SPCPlugin().check_stability(cleaned(x))
    cap = json.loads(SPCPlugin().assess_capability(stab))["capability"]
    assert cap["cpk"] is None and not cap["cpk_valid"] and cap["verdict"].startswith("Not assessed")


# ---------------------------------------------------------------- service wrapper and chains
def test_kernel_registers_five_functions(service):
    names = {r["function"] for r in service.list_functions()}
    assert names == {"data.load_measurements", "data.clean_measurements", "spc.check_stability",
                     "spc.assess_capability", "report.write_report"}


def test_full_chain_passes_output_forward_and_saves_each_step(service, tmp_path):
    res = asyncio.run(service.quality_report(DATA, "M1"))
    assert res.status == "completed" and len(res.steps) == 5
    assert "Verdict:** Capable" in res.output
    saved = sorted(p.name for p in (tmp_path / "report_M1").iterdir())
    assert saved == ["1_load_measurements.json", "2_clean_measurements.json", "3_check_stability.json",
                     "4_assess_capability.json", "5_write_report.md", "chain_log.json"]
    # step 3's output is exactly what step 4 received and built on
    step3 = json.loads((tmp_path / "report_M1" / "3_check_stability.json").read_text())
    step4 = json.loads((tmp_path / "report_M1" / "4_assess_capability.json").read_text())
    assert step4["stability"] == step3["stability"]


def test_chain_result_equals_manual_calls(service):
    d, s = DataPlugin(), SPCPlugin()
    manual = s.assess_capability(s.check_stability(d.clean_measurements(d.load_measurements(str(DATA), "M2"), LSL, USL)))
    chain = asyncio.run(service.run_chain("cmp", service.quality_chain(DATA, "M2")[:4], save=False))
    assert json.loads(manual) == json.loads(chain.output)


def test_fleet_summary_verdicts(service):
    rows = {r["machine"]: r for r in asyncio.run(service.fleet_summary(DATA, ["M1", "M2", "M3"]))}
    assert rows["M1"]["verdict"] == "Capable"
    assert rows["M2"]["verdict"] == "Not capable"           # off-centre
    assert rows["M3"]["in_control"] is False and rows["M3"]["cpk"] is None


@pytest.mark.parametrize("file_name, machine, failed_at, message", [
    ("no_such_file.csv", "M1", "data.load_measurements", "File not found"),
    ("test_wrong_column.csv", "M1", "data.load_measurements", "missing column"),
    ("shaft_diameters.csv", "M9", "data.load_measurements", "No rows for machine"),
    ("test_too_few.csv", "M2", "spc.check_stability", "at least 10"),
    ("test_constant.csv", "M1", "spc.check_stability", "no variation"),
])
def test_chain_stops_at_failing_step(service, file_name, machine, failed_at, message):
    res = asyncio.run(service.quality_report(ROOT / "data" / file_name, machine))
    assert res.status == "failed" and res.failed_step == failed_at and message in res.error


def test_invalid_spec_rejected(service):
    res = asyncio.run(service.run_chain("bad_spec", service.quality_chain(DATA, "M1", lsl=25.05, usl=24.95)))
    assert res.failed_step == "data.clean_measurements" and "must be smaller" in res.error


def test_wrong_order_is_caught(service):
    steps = [ChainStep("data", "load_measurements", args={"file_path": str(DATA), "machine_id": "M1"}),
             ChainStep("spc", "check_stability", input_name="clean_json")]
    res = asyncio.run(service.run_chain("order", steps))
    assert "Check the order" in res.error


def test_unknown_function_lists_available(service):
    with pytest.raises(WorkflowError, match="Available"):
        asyncio.run(service.run_function("spc", "predict_future"))


def test_bad_json_between_steps():
    with pytest.raises(PluginInputError, match="expected JSON"):
        SPCPlugin().check_stability("not json")
