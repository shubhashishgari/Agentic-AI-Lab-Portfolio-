"""
Process Quality Analysis API
Lab 3: FastAPI Service with Custom Actions and OpenAPI Specification

Author: Shubhashish Garimella (Reg. No. 24215225)
B.Sc. Data Science and AI, Christ University Delhi NCR

A small statistical quality control (SQC) service. It answers the question a
quality engineer asks every shift: "Is this machine producing parts within
specification, and is the process stable?"

Custom actions:
  1. Process capability analysis   POST /analyze/capability
  2. Control chart (I-MR) analysis  POST /analyze/control-chart
  3. Outlier detection (IQR / z)    POST /analyze/outliers
  4. Machine quality report         GET  /machines/{machine_id}/report

Run locally:
  uvicorn main:app --reload
Then open http://127.0.0.1:8000/docs
"""

from enum import Enum
from functools import lru_cache
from math import erf, isfinite, sqrt
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DATA_PATH = Path(__file__).parent / "data" / "shaft_diameters.csv"

# Engineering specification for the shafts in the sample dataset (mm)
SPEC = {"nominal": 25.00, "lsl": 24.95, "usl": 25.05}

# Statistical constants for an individuals (I-MR) chart, moving range of size 2
D2 = 1.128  # converts average moving range into an estimate of sigma
D4 = 3.267  # upper control limit factor for the moving range chart

# Rule of thumb used in industry for capability indices
CAPABLE_CPK = 1.33
MARGINAL_CPK = 1.00

SAMPLE_MEASUREMENTS = [
    25.003, 24.990, 25.008, 25.009, 24.981, 24.987, 25.001, 24.997,
    25.000, 24.991, 25.009, 25.008, 25.000, 25.012, 24.996, 24.992,
    25.004, 25.006, 24.999, 25.002,
]

tags_metadata = [
    {"name": "General", "description": "Welcome and health endpoints."},
    {"name": "Dataset", "description": "Browse and summarise the sample shaft diameter dataset."},
    {
        "name": "Custom Actions",
        "description": "Data science actions: capability analysis, control charts and outlier detection. "
        "They accept any list of measurements, so they work on your own data too.",
    },
]

app = FastAPI(
    title="Process Quality Analysis API",
    description=(
        "A statistical quality control service for manufacturing data. "
        "It summarises measurement data, checks whether a process is **capable** of meeting its "
        "specification (Cp, Cpk, Pp, Ppk), whether it is **stable** over time (I-MR control chart "
        "with Western Electric / Nelson run rules), and flags **outliers** (IQR or z-score).\n\n"
        "Sample data: 300 diameter measurements of steel shafts from three CNC lathes "
        "(spec 25.00 mm +/- 0.05 mm)."
    ),
    version="1.0.0",
    contact={"name": "Shubhashish Garimella", "url": "https://github.com/"},
    openapi_tags=tags_metadata,
)


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


class AnalysisError(Exception):
    """Raised when the input is valid in shape but cannot be analysed (e.g. zero variation)."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


@app.exception_handler(AnalysisError)
async def analysis_error_handler(request: Request, exc: AnalysisError):
    return JSONResponse(status_code=400, content={"error": "Analysis failed", "detail": exc.message})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """Return validation errors in a short, readable format instead of the raw Pydantic output."""
    problems = []
    for err in exc.errors():
        location = ".".join(str(part) for part in err.get("loc", []) if part != "body")
        problems.append({"field": location or "body", "message": err.get("msg", "Invalid value")})
    return JSONResponse(status_code=422, content={"error": "Invalid input", "problems": problems})


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def load_dataset() -> pd.DataFrame:
    df = pd.read_csv(DATA_PATH, parse_dates=["timestamp"])
    return df.sort_values(["machine_id", "timestamp"]).reset_index(drop=True)


def get_dataset() -> pd.DataFrame:
    """Dependency: gives each endpoint the dataset, or a clear 503 if the file is missing."""
    try:
        return load_dataset()
    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="Dataset not found. Run 'python data/generate_data.py' to create it.",
        )


# ---------------------------------------------------------------------------
# Schemas (request and response models)
# ---------------------------------------------------------------------------


class OutlierMethod(str, Enum):
    iqr = "iqr"
    zscore = "zscore"


class Shift(str, Enum):
    morning = "Morning"
    evening = "Evening"
    night = "Night"


class MeasurementsIn(BaseModel):
    measurements: list[float] = Field(
        ...,
        min_length=10,
        max_length=10000,
        description="Measurements in time order (at least 10).",
    )

    @field_validator("measurements")
    @classmethod
    def values_must_be_finite(cls, values: list[float]) -> list[float]:
        if not all(isfinite(v) for v in values):
            raise ValueError("measurements must not contain NaN or infinite values")
        return values


class CapabilityIn(MeasurementsIn):
    lsl: float = Field(..., description="Lower specification limit")
    usl: float = Field(..., description="Upper specification limit")
    target: Optional[float] = Field(None, description="Target value (defaults to the midpoint of LSL and USL)")

    model_config = {
        "json_schema_extra": {
            "example": {"measurements": SAMPLE_MEASUREMENTS, "lsl": 24.95, "usl": 25.05, "target": 25.00}
        }
    }

    @model_validator(mode="after")
    def check_limits(self):
        if self.usl <= self.lsl:
            raise ValueError("usl must be greater than lsl")
        if self.target is not None and not (self.lsl <= self.target <= self.usl):
            raise ValueError("target must lie between lsl and usl")
        return self


class ControlChartIn(MeasurementsIn):
    model_config = {"json_schema_extra": {"example": {"measurements": SAMPLE_MEASUREMENTS}}}


class OutlierIn(MeasurementsIn):
    method: OutlierMethod = Field(OutlierMethod.iqr, description="'iqr' (Tukey fences) or 'zscore'")
    threshold: Optional[float] = Field(
        None,
        gt=0,
        le=10,
        description="IQR multiplier (default 1.5) or z-score cut-off (default 3.0)",
    )

    model_config = {
        "json_schema_extra": {
            "example": {"measurements": SAMPLE_MEASUREMENTS[:15] + [25.15], "method": "iqr", "threshold": 1.5}
        }
    }


class ErrorOut(BaseModel):
    error: str
    detail: str


class Problem(BaseModel):
    field: str
    message: str


class ValidationErrorOut(BaseModel):
    error: str = "Invalid input"
    problems: list[Problem]


class NotFoundOut(BaseModel):
    detail: str


ERR_400 = {400: {"model": ErrorOut, "description": "Valid input that cannot be analysed (e.g. zero variation)"}}
ERR_404 = {404: {"model": NotFoundOut, "description": "Machine not found"}}
ERR_422 = {422: {"model": ValidationErrorOut, "description": "Input failed validation"}}


class CapabilityOut(BaseModel):
    n: int
    mean: float
    std_overall: float = Field(description="Sample standard deviation of all data (long-term sigma)")
    std_within: float = Field(description="Short-term sigma estimated from the average moving range (MR-bar / d2)")
    cp: float
    cpk: float
    cpu: float
    cpl: float
    pp: float
    ppk: float
    sigma_level: float = Field(description="Distance from the mean to the nearest spec limit, in within-sigma units (3 x Cpk)")
    observed_out_of_spec: int
    expected_ppm_out_of_spec: float = Field(description="Parts per million expected outside spec, assuming normality (overall sigma)")
    verdict: str
    interpretation: list[str]


class Signal(BaseModel):
    index: int
    value: float
    rule: str


class ChartLimits(BaseModel):
    center_line: float
    ucl: float
    lcl: float


class ControlChartOut(BaseModel):
    n: int
    individuals_chart: ChartLimits
    moving_range_chart: ChartLimits
    sigma_estimate: float
    excluded_from_limits: list[int] = Field(
        description="Indices of points left out when calculating the revised control limits (they still appear as signals)"
    )
    in_control: bool
    signals: list[Signal]
    interpretation: str


class Outlier(BaseModel):
    index: int
    value: float
    score: float = Field(description="z-score, or distance beyond the nearest fence in IQR units")


class OutlierOut(BaseModel):
    method: OutlierMethod
    threshold: float
    lower_bound: float
    upper_bound: float
    n: int
    n_outliers: int
    outliers: list[Outlier]
    mean_with_outliers: float
    mean_without_outliers: float
    std_with_outliers: float
    std_without_outliers: float


# ---------------------------------------------------------------------------
# Statistical functions (pure functions, easy to test on their own)
# ---------------------------------------------------------------------------


def normal_cdf(z: float) -> float:
    return 0.5 * (1 + erf(z / sqrt(2)))


def within_sigma(values: np.ndarray) -> float:
    """Short-term standard deviation from the average moving range: sigma = MR-bar / d2."""
    moving_ranges = np.abs(np.diff(values))
    return float(moving_ranges.mean() / D2)


def capability_analysis(values: list[float], lsl: float, usl: float, target: Optional[float]) -> dict:
    x = np.asarray(values, dtype=float)
    mean = float(x.mean())
    s_overall = float(x.std(ddof=1))
    s_within = within_sigma(x)

    if s_overall == 0 or s_within == 0:
        raise AnalysisError(
            "Measurements show zero variation, so capability indices are undefined. "
            "Check that the gauge resolution is fine enough."
        )

    tolerance = usl - lsl
    cp = tolerance / (6 * s_within)
    cpu = (usl - mean) / (3 * s_within)
    cpl = (mean - lsl) / (3 * s_within)
    cpk = min(cpu, cpl)
    pp = tolerance / (6 * s_overall)
    ppk = min((usl - mean) / (3 * s_overall), (mean - lsl) / (3 * s_overall))

    p_out = normal_cdf((lsl - mean) / s_overall) + (1 - normal_cdf((usl - mean) / s_overall))
    observed_out = int(((x < lsl) | (x > usl)).sum())

    if cpk >= CAPABLE_CPK:
        verdict = "Capable"
    elif cpk >= MARGINAL_CPK:
        verdict = "Marginally capable"
    else:
        verdict = "Not capable"

    notes = [f"Cpk = {cpk:.2f}. Industry rule of thumb: >= 1.33 capable, 1.00 to 1.33 marginal, < 1.00 not capable."]
    if cpk < 0:
        notes.append("The process mean lies outside the specification limits.")
    if cp >= CAPABLE_CPK and cp - cpk > 0.25:
        side = "upper" if cpu < cpl else "lower"
        notes.append(
            f"Cp ({cp:.2f}) is much higher than Cpk ({cpk:.2f}): the spread is fine but the process is "
            f"off-centre, closer to the {side} limit. Re-centring the machine should fix it."
        )
    if cp < MARGINAL_CPK:
        notes.append("Cp is below 1: the process spread is wider than the tolerance. Reduce variation, not just the mean.")
    if pp < cp * 0.8:
        notes.append(
            "Pp is clearly lower than Cp: long-term variation exceeds short-term variation, "
            "which suggests the process shifted or drifted during the run. Check the control chart."
        )
    centre = target if target is not None else (lsl + usl) / 2
    notes.append(f"Mean is {mean - centre:+.4f} from the target of {centre}.")

    return {
        "n": int(x.size),
        "mean": round(mean, 5),
        "std_overall": round(s_overall, 6),
        "std_within": round(s_within, 6),
        "cp": round(cp, 3),
        "cpk": round(cpk, 3),
        "cpu": round(cpu, 3),
        "cpl": round(cpl, 3),
        "pp": round(pp, 3),
        "ppk": round(ppk, 3),
        "sigma_level": round(3 * cpk, 2),
        "observed_out_of_spec": observed_out,
        "expected_ppm_out_of_spec": round(p_out * 1_000_000, 1),
        "verdict": verdict,
        "interpretation": notes,
    }


def control_chart_analysis(values: list[float]) -> dict:
    """
    Individuals and Moving Range (I-MR) chart with three run rules:
      Rule 1: a point beyond the 3-sigma control limits
      Rule 2: 8 consecutive points on the same side of the centre line (shift)
      Rule 3: 6 consecutive points steadily increasing or decreasing (trend)

    Control limits are "revised": points beyond the limits are excluded and the limits are
    recalculated until no new points fall outside. Without this, one extreme spike pulls the
    centre line towards itself and inflates sigma, which hides real signals and creates false
    Rule 2 signals on the ordinary points.
    """
    x = np.asarray(values, dtype=float)
    if float(np.abs(np.diff(x)).mean()) == 0:
        raise AnalysisError("All consecutive measurements are identical, so control limits cannot be estimated.")

    diffs = np.abs(np.diff(x))

    def limits_from(mask: np.ndarray) -> tuple[float, float]:
        # centre = mean of kept points; MR-bar = mean of moving ranges where both neighbours are kept
        pairs = mask[1:] & mask[:-1]
        return float(x[mask].mean()), float(diffs[pairs].mean()) if pairs.any() else 0.0

    keep = np.ones(len(x), dtype=bool)
    centre, mr_bar = limits_from(keep)
    for _ in range(10):
        sigma = mr_bar / D2
        new_keep = (x <= centre + 3 * sigma) & (x >= centre - 3 * sigma)
        if (new_keep == keep).all() or new_keep.sum() < max(5, len(x) // 2):
            break
        new_centre, new_mr_bar = limits_from(new_keep)
        if new_mr_bar == 0:
            break
        keep, centre, mr_bar = new_keep, new_centre, new_mr_bar

    sigma = mr_bar / D2
    ucl, lcl = centre + 3 * sigma, centre - 3 * sigma

    excluded = [int(i) for i in np.flatnonzero(~keep)]
    signals: list[dict] = []

    # Rule 1
    for i, v in enumerate(x):
        if v > ucl or v < lcl:
            signals.append({"index": i, "value": float(v), "rule": "Rule 1: beyond 3-sigma limit"})

    # Rule 2: report the point that completes each run of 8
    side = np.sign(x - centre)
    run = 0
    for i in range(len(x)):
        run = run + 1 if i > 0 and side[i] == side[i - 1] and side[i] != 0 else 1
        if run >= 8:
            where = "above" if side[i] > 0 else "below"
            signals.append({"index": i, "value": float(x[i]), "rule": f"Rule 2: 8+ points in a row {where} centre line"})

    # Rule 3: 6 points in a row steadily increasing or decreasing = 5 consecutive same-direction steps
    step = np.sign(np.diff(x))
    run = 0
    for j in range(len(step)):
        run = run + 1 if j > 0 and step[j] == step[j - 1] and step[j] != 0 else 1
        if run >= 5:
            direction = "increasing" if step[j] > 0 else "decreasing"
            signals.append({"index": j + 1, "value": float(x[j + 1]), "rule": f"Rule 3: 6+ points steadily {direction}"})

    signals.sort(key=lambda s: (s["index"], s["rule"]))
    for s in signals:
        s["value"] = round(s["value"], 5)

    in_control = len(signals) == 0
    if in_control:
        message = "No special-cause signals: the process is stable (in statistical control)."
    else:
        rules = sorted({s["rule"].split(":")[0] for s in signals})
        message = (
            f"{len(signals)} signal(s) found ({', '.join(rules)}). The process is not stable: "
            "investigate special causes such as tool wear, setup changes or measurement errors."
        )

    return {
        "n": int(x.size),
        "individuals_chart": {"center_line": round(centre, 5), "ucl": round(ucl, 5), "lcl": round(lcl, 5)},
        "moving_range_chart": {"center_line": round(mr_bar, 5), "ucl": round(D4 * mr_bar, 5), "lcl": 0.0},
        "sigma_estimate": round(sigma, 6),
        "excluded_from_limits": excluded,
        "in_control": in_control,
        "signals": signals,
        "interpretation": message,
    }


def outlier_analysis(values: list[float], method: OutlierMethod, threshold: Optional[float]) -> dict:
    x = np.asarray(values, dtype=float)

    if method == OutlierMethod.iqr:
        k = threshold if threshold is not None else 1.5
        q1, q3 = np.percentile(x, [25, 75])
        iqr = q3 - q1
        if iqr == 0:
            raise AnalysisError("Interquartile range is zero, so IQR fences cannot be computed. Try method 'zscore'.")
        lower, upper = q1 - k * iqr, q3 + k * iqr
        scores = np.where(x < lower, (lower - x) / iqr, np.where(x > upper, (x - upper) / iqr, 0.0))
    else:
        k = threshold if threshold is not None else 3.0
        mean, sd = x.mean(), x.std(ddof=1)
        if sd == 0:
            raise AnalysisError("Standard deviation is zero, so z-scores cannot be computed.")
        lower, upper = mean - k * sd, mean + k * sd
        scores = np.abs((x - mean) / sd)

    mask = (x < lower) | (x > upper)
    clean = x[~mask]

    return {
        "method": method,
        "threshold": k,
        "lower_bound": round(float(lower), 5),
        "upper_bound": round(float(upper), 5),
        "n": int(x.size),
        "n_outliers": int(mask.sum()),
        "outliers": [
            {"index": int(i), "value": round(float(x[i]), 5), "score": round(float(scores[i]), 3)}
            for i in np.flatnonzero(mask)
        ],
        "mean_with_outliers": round(float(x.mean()), 5),
        "mean_without_outliers": round(float(clean.mean()), 5),
        "std_with_outliers": round(float(x.std(ddof=1)), 6),
        "std_without_outliers": round(float(clean.std(ddof=1)), 6) if clean.size > 1 else 0.0,
    }


def describe(series: pd.Series) -> dict:
    q1, median, q3 = series.quantile([0.25, 0.5, 0.75])
    out_of_spec = ((series < SPEC["lsl"]) | (series > SPEC["usl"])).sum()
    return {
        "count": int(series.count()),
        "mean": round(float(series.mean()), 5),
        "std": round(float(series.std()), 6),
        "min": round(float(series.min()), 4),
        "q1": round(float(q1), 4),
        "median": round(float(median), 4),
        "q3": round(float(q3), 4),
        "max": round(float(series.max()), 4),
        "skewness": round(float(series.skew()), 3),
        "missing_values": int(series.isna().sum()),
        "out_of_spec": int(out_of_spec),
        "out_of_spec_pct": round(100 * float(out_of_spec) / max(int(series.count()), 1), 2),
    }


# ---------------------------------------------------------------------------
# Endpoints: General
# ---------------------------------------------------------------------------


@app.get("/", tags=["General"], summary="Welcome")
def home():
    return {
        "message": "Welcome to the Process Quality Analysis API",
        "purpose": "Check whether a manufacturing process is capable, stable and free of outliers.",
        "dataset": "300 shaft diameter measurements from machines M1, M2 and M3",
        "specification_mm": SPEC,
        "endpoints": {
            "GET /dataset/summary": "Descriptive statistics, overall and per machine",
            "GET /dataset/records": "Browse measurements with filters",
            "GET /machines/{machine_id}/report": "Full quality report for one machine",
            "POST /analyze/capability": "Custom action: process capability (Cp, Cpk, Pp, Ppk)",
            "POST /analyze/control-chart": "Custom action: I-MR control chart with run rules",
            "POST /analyze/outliers": "Custom action: outlier detection (IQR or z-score)",
        },
        "docs": {"swagger_ui": "/docs", "redoc": "/redoc", "openapi_spec": "/openapi.json"},
    }


@app.get("/health", tags=["General"], summary="Health check")
def health(df: pd.DataFrame = Depends(get_dataset)):
    return {"status": "ok", "records_loaded": int(len(df))}


# ---------------------------------------------------------------------------
# Endpoints: Dataset
# ---------------------------------------------------------------------------


@app.get("/dataset/summary", tags=["Dataset"], summary="Descriptive statistics of the dataset")
def dataset_summary(df: pd.DataFrame = Depends(get_dataset)):
    return {
        "specification_mm": SPEC,
        "machines": sorted(df["machine_id"].unique().tolist()),
        "date_range": {"start": df["timestamp"].min().isoformat(), "end": df["timestamp"].max().isoformat()},
        "overall": describe(df["diameter_mm"]),
        "by_machine": {m: describe(g["diameter_mm"]) for m, g in df.groupby("machine_id")},
        "by_shift": {s: describe(g["diameter_mm"]) for s, g in df.groupby("shift")},
    }


@app.get(
    "/dataset/records",
    tags=["Dataset"],
    summary="Browse measurement records",
    responses={**ERR_404, **ERR_422},
)
def dataset_records(
    machine_id: Optional[str] = Query(None, description="Filter by machine, e.g. M1", pattern=r"^M\d+$"),
    shift: Optional[Shift] = Query(None, description="Filter by shift"),
    out_of_spec_only: bool = Query(False, description="Return only parts outside the specification"),
    limit: int = Query(20, ge=1, le=300, description="Maximum rows to return"),
    offset: int = Query(0, ge=0, description="Rows to skip (for paging)"),
    df: pd.DataFrame = Depends(get_dataset),
):
    data = df
    if machine_id:
        if machine_id not in set(df["machine_id"]):
            raise HTTPException(status_code=404, detail=f"Machine '{machine_id}' not found in the dataset")
        data = data[data["machine_id"] == machine_id]
    if shift:
        data = data[data["shift"] == shift.value]
    if out_of_spec_only:
        data = data[(data["diameter_mm"] < SPEC["lsl"]) | (data["diameter_mm"] > SPEC["usl"])]

    page = data.iloc[offset : offset + limit].copy()
    page["timestamp"] = page["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    return {"total_matching": int(len(data)), "returned": int(len(page)), "offset": offset, "records": page.to_dict(orient="records")}


@app.get(
    "/machines/{machine_id}/report",
    tags=["Custom Actions"],
    summary="Full quality report for one machine",
    responses=ERR_404,
)
def machine_report(machine_id: str, df: pd.DataFrame = Depends(get_dataset)):
    """
    Runs all three custom actions on one machine's data against the dataset specification
    and returns a single verdict a supervisor can act on.
    """
    data = df[df["machine_id"] == machine_id.upper()]
    if data.empty:
        available = ", ".join(sorted(df["machine_id"].unique()))
        raise HTTPException(status_code=404, detail=f"Machine '{machine_id}' not found. Available: {available}")

    values = data.sort_values("timestamp")["diameter_mm"].tolist()
    capability = capability_analysis(values, SPEC["lsl"], SPEC["usl"], SPEC["nominal"])
    chart = control_chart_analysis(values)
    outliers = outlier_analysis(values, OutlierMethod.iqr, 1.5)

    if not chart["in_control"]:
        action = "Process is unstable. Find and remove special causes before trusting the capability figures."
    elif capability["verdict"] != "Capable":
        action = "Process is stable but not capable. Reduce variation or re-centre the process."
    else:
        action = "Process is stable and capable. Continue routine monitoring."

    return {
        "machine_id": machine_id.upper(),
        "specification_mm": SPEC,
        "summary": describe(data["diameter_mm"]),
        "capability": capability,
        "control_chart": chart,
        "outliers": outliers,
        "recommended_action": action,
    }


# ---------------------------------------------------------------------------
# Endpoints: Custom actions on user-supplied data
# ---------------------------------------------------------------------------


@app.post(
    "/analyze/capability",
    tags=["Custom Actions"],
    response_model=CapabilityOut,
    summary="Process capability analysis",
    responses={**ERR_400, **ERR_422},
)
def analyze_capability(body: CapabilityIn):
    """
    Measures how well a process fits inside its specification limits.

    - **Cp / Cpk** use short-term (within) sigma: potential capability.
    - **Pp / Ppk** use overall sigma: actual long-term performance.
    - Cp ignores centring; Cpk penalises a mean that is off-centre.
    """
    return capability_analysis(body.measurements, body.lsl, body.usl, body.target)


@app.post(
    "/analyze/control-chart",
    tags=["Custom Actions"],
    response_model=ControlChartOut,
    summary="I-MR control chart analysis",
    responses={**ERR_400, **ERR_422},
)
def analyze_control_chart(body: ControlChartIn):
    """
    Builds an Individuals and Moving Range chart from time-ordered data and flags special-cause
    variation using three run rules (beyond 3 sigma, 8 in a row on one side, 6 in a row trending).
    """
    return control_chart_analysis(body.measurements)


@app.post(
    "/analyze/outliers",
    tags=["Custom Actions"],
    response_model=OutlierOut,
    summary="Outlier detection",
    responses={**ERR_400, **ERR_422},
)
def analyze_outliers(body: OutlierIn):
    """
    Flags unusual values using Tukey's IQR fences (robust, default) or z-scores.
    Also shows how much the outliers distort the mean and standard deviation.
    """
    return outlier_analysis(body.measurements, body.method, body.threshold)
