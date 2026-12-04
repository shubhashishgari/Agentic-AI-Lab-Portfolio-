"""
Generates the sample dataset used by the API: data/shaft_diameters.csv

Scenario: a workshop turns steel shafts on three CNC lathes.
Specification: nominal diameter 25.00 mm, tolerance +/- 0.05 mm
(LSL = 24.95 mm, USL = 25.05 mm).

Each machine is simulated with a different, realistic behaviour so the
analysis endpoints have something interesting to find:
  M1 - well centred, low variation (a capable process)
  M2 - low variation but centred too high (off-centre process)
  M3 - starts centred, then the tool wears and the mean drifts upward,
       plus one gauge/recording error (a single extreme outlier)

Run:  python data/generate_data.py
The fixed random seed makes the file identical every time.
"""

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 2
N_PER_MACHINE = 100
START = pd.Timestamp("2026-11-02 08:00")

def shift_of(hour: int) -> str:
    if 6 <= hour < 14:
        return "Morning"
    if 14 <= hour < 22:
        return "Evening"
    return "Night"


rng = np.random.default_rng(SEED)
rows = []

for machine in ["M1", "M2", "M3"]:
    for i in range(N_PER_MACHINE):
        if machine == "M1":
            value = rng.normal(25.000, 0.010)
        elif machine == "M2":
            value = rng.normal(25.025, 0.010)
        else:
            drift = 0.0 if i < 60 else 0.0009 * (i - 60)  # tool wear after part 60
            value = rng.normal(25.000 + drift, 0.010)
            if i == 45:
                value = 25.150  # recording error

        timestamp = START + pd.Timedelta(minutes=15 * i)
        rows.append(
            {
                "sample_id": f"{machine}-{i + 1:03d}",
                "timestamp": timestamp.isoformat(),
                "machine_id": machine,
                "shift": shift_of(timestamp.hour),
                "operator": {"M1": "OP-11", "M2": "OP-12", "M3": "OP-13"}[machine],
                "diameter_mm": round(float(value), 4),
            }
        )

out = Path(__file__).parent / "shaft_diameters.csv"
pd.DataFrame(rows).to_csv(out, index=False)
print(f"Wrote {len(rows)} rows to {out}")
