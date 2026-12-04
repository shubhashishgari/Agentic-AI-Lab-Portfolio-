"""
Automated tests for the Process Quality Analysis API.
Run:  pytest -v
"""

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)

STABLE = [25.003, 24.990, 25.008, 25.009, 24.981, 24.987, 25.001, 24.997, 25.000, 24.991,
          25.009, 25.008, 25.000, 25.012, 24.996, 24.992, 25.004, 25.006, 24.999, 25.002]


# ---------- General ----------

def test_home():
    r = client.get("/")
    assert r.status_code == 200
    assert "Welcome" in r.json()["message"]


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["records_loaded"] == 300


def test_openapi_spec_available():
    r = client.get("/openapi.json")
    assert r.status_code == 200
    paths = r.json()["paths"]
    assert "/analyze/capability" in paths and "/analyze/control-chart" in paths


# ---------- Dataset ----------

def test_summary_has_all_machines():
    r = client.get("/dataset/summary")
    assert r.status_code == 200
    assert set(r.json()["by_machine"]) == {"M1", "M2", "M3"}


def test_records_filter_and_paging():
    r = client.get("/dataset/records", params={"machine_id": "M2", "limit": 5})
    body = r.json()
    assert r.status_code == 200
    assert body["returned"] == 5
    assert all(rec["machine_id"] == "M2" for rec in body["records"])


def test_records_unknown_machine_404():
    assert client.get("/dataset/records", params={"machine_id": "M9"}).status_code == 404


def test_records_invalid_limit_422():
    r = client.get("/dataset/records", params={"limit": 0})
    assert r.status_code == 422
    assert r.json()["error"] == "Invalid input"


# ---------- Machine reports (the three machines tell three different stories) ----------

def test_m1_stable_and_capable():
    r = client.get("/machines/M1/report").json()
    assert r["control_chart"]["in_control"] is True
    assert r["capability"]["verdict"] == "Capable"


def test_m2_stable_but_off_centre():
    cap = client.get("/machines/M2/report").json()["capability"]
    assert cap["verdict"] == "Not capable"
    assert cap["cp"] > cap["cpk"] * 1.5  # good spread, bad centring


def test_m3_unstable_with_outlier():
    r = client.get("/machines/m3/report").json()  # lower-case id also accepted
    assert r["control_chart"]["in_control"] is False
    assert 25.15 in [o["value"] for o in r["outliers"]["outliers"]]


def test_unknown_machine_report_404():
    assert client.get("/machines/X1/report").status_code == 404


# ---------- Custom action 1: capability ----------

def test_capability_valid():
    r = client.post("/analyze/capability", json={"measurements": STABLE, "lsl": 24.95, "usl": 25.05})
    assert r.status_code == 200
    body = r.json()
    assert body["cpk"] <= body["cp"]  # Cpk can never exceed Cp
    assert body["n"] == len(STABLE)


def test_capability_usl_below_lsl_422():
    r = client.post("/analyze/capability", json={"measurements": STABLE, "lsl": 25.05, "usl": 24.95})
    assert r.status_code == 422


def test_capability_too_few_values_422():
    r = client.post("/analyze/capability", json={"measurements": [25.0, 25.1], "lsl": 24.9, "usl": 25.1})
    assert r.status_code == 422


def test_capability_zero_variation_400():
    r = client.post("/analyze/capability", json={"measurements": [25.0] * 12, "lsl": 24.9, "usl": 25.1})
    assert r.status_code == 400
    assert r.json()["error"] == "Analysis failed"


def test_capability_non_numeric_422():
    r = client.post("/analyze/capability", json={"measurements": ["a"] * 12, "lsl": 24.9, "usl": 25.1})
    assert r.status_code == 422


# ---------- Custom action 2: control chart ----------

def test_control_chart_detects_spike():
    data = STABLE[:15] + [25.20] + STABLE[15:]
    r = client.post("/analyze/control-chart", json={"measurements": data})
    assert r.status_code == 200
    rules = [s["rule"] for s in r.json()["signals"]]
    assert any(rule.startswith("Rule 1") for rule in rules)


def test_control_chart_spike_does_not_create_false_signals():
    """Revised limits: the spike is excluded from the limits, so ordinary points are not flagged."""
    data = STABLE[:15] + [25.20] + STABLE[15:]
    r = client.post("/analyze/control-chart", json={"measurements": data}).json()
    assert r["excluded_from_limits"] == [15]
    assert [s["index"] for s in r["signals"]] == [15]


def test_control_chart_detects_trend():
    trend = [25.000 + 0.002 * i for i in range(12)]
    r = client.post("/analyze/control-chart", json={"measurements": trend}).json()
    assert any(s["rule"].startswith("Rule 3") for s in r["signals"])


# ---------- Custom action 3: outliers ----------

def test_outliers_iqr():
    r = client.post("/analyze/outliers", json={"measurements": STABLE + [25.15], "method": "iqr"})
    body = r.json()
    assert r.status_code == 200
    assert body["n_outliers"] == 1 and body["outliers"][0]["value"] == 25.15


def test_outliers_zscore_default_threshold():
    r = client.post("/analyze/outliers", json={"measurements": STABLE + [25.15], "method": "zscore"})
    assert r.json()["threshold"] == 3.0


def test_outliers_invalid_method_422():
    r = client.post("/analyze/outliers", json={"measurements": STABLE, "method": "median"})
    assert r.status_code == 422


def test_outliers_negative_threshold_422():
    r = client.post("/analyze/outliers", json={"measurements": STABLE, "threshold": -1})
    assert r.status_code == 422
