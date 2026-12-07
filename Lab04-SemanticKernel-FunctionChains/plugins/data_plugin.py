"""DataPlugin: load measurements and clean them.

Functions
- load_measurements:  CSV file  -> raw records for one machine
- clean_measurements: raw records -> numeric values, with every removed row and its reason
"""
from pathlib import Path
from typing import Annotated

import numpy as np
import pandas as pd
from semantic_kernel.functions import kernel_function

from plugins.common import PluginInputError, from_json, to_json

REQUIRED_COLUMNS = {"sample_id", "machine_id", "diameter_mm"}


class DataPlugin:
    """Reading and cleaning measurement data."""

    @kernel_function(
        name="load_measurements",
        description="Load diameter measurements for one machine from a CSV file.",
    )
    def load_measurements(
        self,
        file_path: Annotated[str, "Path to the CSV file"],
        machine_id: Annotated[str, "Machine to analyse, for example M1"],
    ) -> Annotated[str, "JSON with the raw records for that machine"]:
        path = Path(file_path)
        if not path.exists():
            raise PluginInputError(f"File not found: {file_path}")
        if path.suffix.lower() != ".csv":
            raise PluginInputError(f"Expected a .csv file, got '{path.suffix}'.")
        try:
            # Read every column as text: numeric conversion happens in the cleaning step,
            # so that bad values are reported instead of silently becoming NaN here.
            df = pd.read_csv(path, dtype=str, keep_default_na=False)
        except pd.errors.EmptyDataError as err:
            raise PluginInputError(f"The file {path.name} is empty.") from err

        missing = REQUIRED_COLUMNS - set(df.columns)
        if missing:
            raise PluginInputError(
                f"{path.name} is missing column(s): {', '.join(sorted(missing))}. "
                f"Found: {', '.join(df.columns)}."
            )

        machine_id = machine_id.strip().upper()
        rows = df[df["machine_id"].str.upper() == machine_id]
        if rows.empty:
            available = ", ".join(sorted(df["machine_id"].unique()))
            raise PluginInputError(f"No rows for machine '{machine_id}'. Available: {available}.")

        records = [
            {"sample_id": r.sample_id, "timestamp": getattr(r, "timestamp", ""), "raw_value": r.diameter_mm}
            for r in rows.itertuples(index=False)
        ]
        return to_json({
            "stage": "loaded",
            "source": path.name,
            "machine_id": machine_id,
            "n_rows": len(records),
            "records": records,
        })

    @kernel_function(
        name="clean_measurements",
        description="Remove missing, non-numeric, impossible and gross-error values, keeping a log of each removal.",
    )
    def clean_measurements(
        self,
        dataset_json: Annotated[str, "Output of load_measurements"],
        lsl: Annotated[float, "Lower specification limit in mm"],
        usl: Annotated[float, "Upper specification limit in mm"],
    ) -> Annotated[str, "JSON with the clean values and the cleaning log"]:
        data = from_json(dataset_json, ["loaded"], "clean_measurements")
        if lsl >= usl:
            raise PluginInputError(f"LSL ({lsl}) must be smaller than USL ({usl}).")
        tolerance = usl - lsl

        values, kept_ids, removed = [], [], []
        numeric = []
        for rec in data["records"]:
            raw = str(rec["raw_value"]).strip()
            try:
                x = float(raw)
                if not np.isfinite(x):
                    raise ValueError
            except ValueError:
                removed.append({"sample_id": rec["sample_id"], "raw_value": raw, "reason": "missing or not a number"})
                continue
            if x <= 0:
                removed.append({"sample_id": rec["sample_id"], "raw_value": raw, "reason": "impossible value (zero or negative)"})
                continue
            numeric.append((rec["sample_id"], x, raw))

        if not numeric:
            raise PluginInputError("No numeric measurements left after removing missing and invalid values.")

        # A reading more than one full tolerance width away from the median is far outside
        # anything the machine can produce: almost certainly a typing or gauge error.
        median = float(np.median([x for _, x, _ in numeric]))
        for sample_id, x, raw in numeric:
            if abs(x - median) > tolerance:
                removed.append({
                    "sample_id": sample_id, "raw_value": raw,
                    "reason": f"gross error: {abs(x - median):.4f} mm from the median, more than the tolerance width ({tolerance:.2f} mm)",
                })
            else:
                values.append(x)
                kept_ids.append(sample_id)

        return to_json({
            "stage": "cleaned",
            "source": data["source"],
            "machine_id": data["machine_id"],
            "spec": {"lsl": lsl, "usl": usl},
            "n_raw": data["n_rows"],
            "n_clean": len(values),
            "removed": removed,
            "sample_ids": kept_ids,
            "values": values,
        })
