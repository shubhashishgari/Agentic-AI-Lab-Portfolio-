"""SPCPlugin: statistical process control calculations.

Functions
- check_stability:   clean values -> I-MR control limits and special-cause signals
- assess_capability: stability result -> Cp and Cpk (Cpk only if the process is stable)
"""
from typing import Annotated

import numpy as np
from semantic_kernel.functions import kernel_function

from plugins.common import (CAPABLE_CPK, D2, D4, MARGINAL_CPK, MIN_POINTS, PRELIMINARY_BELOW,
                            PluginInputError, from_json, to_json)


def find_signals(x, centre, ucl, lcl):
    """Apply three standard run rules and return the points that break them.

    Rule 1: a point outside the 3-sigma control limits.
    Rule 2: 8 points in a row on the same side of the centre line (a shift).
    Rule 3: 6 points in a row steadily increasing or decreasing (a trend).
    Only the point that completes each run is reported.
    """
    signals = []
    for i, v in enumerate(x):
        if v > ucl or v < lcl:
            signals.append({"index": i, "value": round(float(v), 4), "rule": "Rule 1: outside control limits"})

    side, run = np.sign(x - centre), 0
    for i in range(len(x)):
        run = run + 1 if i and side[i] == side[i - 1] and side[i] != 0 else 1
        if run == 8:
            where = "above" if side[i] > 0 else "below"
            signals.append({"index": i, "value": round(float(x[i]), 4), "rule": f"Rule 2: 8 points in a row {where} centre"})

    step, run = np.sign(np.diff(x)), 0
    for j in range(len(step)):
        run = run + 1 if j and step[j] == step[j - 1] and step[j] != 0 else 1
        if run == 5:   # 5 steps in the same direction = 6 points
            way = "increasing" if step[j] > 0 else "decreasing"
            signals.append({"index": j + 1, "value": round(float(x[j + 1]), 4), "rule": f"Rule 3: 6 points steadily {way}"})

    return sorted(signals, key=lambda s: s["index"])


class SPCPlugin:
    """Control chart and capability analysis."""

    @kernel_function(
        name="check_stability",
        description="Build an Individuals and Moving Range chart and find special-cause signals.",
    )
    def check_stability(
        self,
        clean_json: Annotated[str, "Output of clean_measurements"],
    ) -> Annotated[str, "JSON with control limits, signals and a stability verdict"]:
        data = from_json(clean_json, ["cleaned"], "check_stability")
        x = np.asarray(data["values"], dtype=float)
        if x.size < MIN_POINTS:
            raise PluginInputError(
                f"Only {x.size} clean measurements; at least {MIN_POINTS} are needed for control limits."
            )

        mr = np.abs(np.diff(x))
        mr_bar = float(mr.mean())
        if mr_bar == 0:
            raise PluginInputError("All consecutive measurements are identical, so there is no variation to analyse.")

        centre = float(x.mean())
        sigma = mr_bar / D2
        ucl, lcl = centre + 3 * sigma, centre - 3 * sigma
        signals = find_signals(x, centre, ucl, lcl)
        for s in signals:
            s["sample_id"] = data["sample_ids"][s["index"]]

        data["stage"] = "stability_checked"
        data["stability"] = {
            "n": int(x.size),
            "centre_line": round(centre, 5),
            "ucl": round(ucl, 5),
            "lcl": round(lcl, 5),
            "mr_bar": round(mr_bar, 5),
            "mr_ucl": round(D4 * mr_bar, 5),
            "sigma_within": round(sigma, 6),
            "preliminary": bool(x.size < PRELIMINARY_BELOW),
            "signals": signals,
            "rules_broken": sorted({s["rule"].split(":")[0] for s in signals}),
            "in_control": not signals,
        }
        return to_json(data)

    @kernel_function(
        name="assess_capability",
        description="Calculate Cp and Cpk from the stability result. Cpk is only valid for a stable process.",
    )
    def assess_capability(
        self,
        stability_json: Annotated[str, "Output of check_stability"],
    ) -> Annotated[str, "JSON with capability indices and a verdict"]:
        data = from_json(stability_json, ["stability_checked"], "assess_capability")
        lsl, usl = data["spec"]["lsl"], data["spec"]["usl"]
        st = data["stability"]
        x = np.asarray(data["values"], dtype=float)
        mean, sigma = float(x.mean()), st["sigma_within"]

        cp = (usl - lsl) / (6 * sigma)
        cpu = (usl - mean) / (3 * sigma)
        cpl = (mean - lsl) / (3 * sigma)
        cpk = min(cpu, cpl)

        if not st["in_control"]:
            verdict = "Not assessed: the process is unstable, so Cpk is not valid yet"
        elif cpk >= CAPABLE_CPK:
            verdict = "Capable"
        elif cpk >= MARGINAL_CPK:
            verdict = "Marginally capable"
        else:
            verdict = "Not capable"

        data["stage"] = "capability_assessed"
        data["capability"] = {
            "mean": round(mean, 5),
            "offset_from_centre": round(mean - (lsl + usl) / 2, 5),
            "cp": round(cp, 3),
            "cpk": round(cpk, 3) if st["in_control"] else None,
            "cpk_if_stable": round(cpk, 3),
            "cpk_valid": st["in_control"],
            "closer_to": "upper" if cpu < cpl else "lower",
            "observed_out_of_spec": int(((x < lsl) | (x > usl)).sum()),
            "verdict": verdict,
        }
        return to_json(data)
