"""ReportPlugin: turn the analysis into a short shift report.

Function
- write_report: capability result -> Markdown report with verdict and recommended actions

The recommendations are rule-based (no language model), so the same data
always gives the same report.
"""
from typing import Annotated

from semantic_kernel.functions import kernel_function

from plugins.common import CAPABLE_CPK, from_json


def recommend(data):
    """Choose actions from what the earlier steps found."""
    st, cap, actions = data["stability"], data["capability"], []
    if data["removed"]:
        actions.append(f"Check the {len(data['removed'])} removed reading(s) at the source: "
                       "gauge, data entry or file export.")
    rules = st["rules_broken"]
    if "Rule 3" in rules:
        actions.append("A steady trend points to tool wear or warm-up: inspect the tool and set a wear-offset schedule.")
    if "Rule 2" in rules:
        actions.append("A run on one side of the centre points to a shift: check the last setup, tool change or material lot.")
    if "Rule 1" in rules:
        actions.append("Investigate each point outside the control limits before trusting any capability figure.")
    if st["in_control"]:
        if cap["cp"] >= CAPABLE_CPK and cap["cpk"] < CAPABLE_CPK:
            actions.append(f"Spread is fine (Cp {cap['cp']:.2f}) but the process sits {cap['offset_from_centre']:+.4f} mm "
                           f"off centre, closer to the {cap['closer_to']} limit: re-centre the machine.")
        elif cap["cp"] < CAPABLE_CPK:
            actions.append("Spread is too wide for the tolerance: reduce variation (fixturing, tool condition, material).")
        else:
            actions.append("Process is stable and capable: keep the current settings and continue routine charting.")
    if st["preliminary"]:
        actions.append(f"Only {st['n']} points: collect at least 25 before fixing the control limits.")
    return actions


class ReportPlugin:
    """Report generation."""

    @kernel_function(
        name="write_report",
        description="Write a Markdown shift report from the capability result.",
    )
    def write_report(
        self,
        capability_json: Annotated[str, "Output of assess_capability"],
    ) -> Annotated[str, "Markdown report"]:
        d = from_json(capability_json, ["capability_assessed"], "write_report")
        st, cap = d["stability"], d["capability"]
        lines = [
            f"# Shift quality report: machine {d['machine_id']}",
            "",
            f"**Verdict:** {cap['verdict']}",
            "",
            f"Source: `{d['source']}` | Spec: {d['spec']['lsl']} to {d['spec']['usl']} mm",
            "",
            "## 1. Data cleaning",
            f"{d['n_raw']} rows read, {d['n_clean']} kept, {len(d['removed'])} removed.",
        ]
        lines += [f"- {r['sample_id']}: `{r['raw_value']}` ({r['reason']})" for r in d["removed"]]
        lines += [
            "",
            "## 2. Stability (Individuals and Moving Range chart)",
            f"Centre line {st['centre_line']} mm, control limits {st['lcl']} to {st['ucl']} mm, "
            f"MR-bar {st['mr_bar']} mm.",
            f"In control: **{'yes' if st['in_control'] else 'no'}**"
            + (f" ({len(st['signals'])} signal(s): {', '.join(st['rules_broken'])})" if st["signals"] else ""),
        ]
        shown = st["signals"][:8]
        lines += [f"- {s['sample_id']} = {s['value']} mm, {s['rule']}" for s in shown]
        if len(st["signals"]) > len(shown):
            lines.append(f"- ... and {len(st['signals']) - len(shown)} more")
        cpk_text = f"{cap['cpk']:.2f}" if cap["cpk_valid"] else f"not valid (would be {cap['cpk_if_stable']:.2f} if stable)"
        lines += [
            "",
            "## 3. Capability",
            f"Mean {cap['mean']} mm ({cap['offset_from_centre']:+.4f} from centre), "
            f"Cp {cap['cp']:.2f}, Cpk {cpk_text}, {cap['observed_out_of_spec']} reading(s) out of spec.",
            "",
            "## 4. Recommended actions",
        ]
        lines += [f"{i}. {a}" for i, a in enumerate(recommend(d), 1)]
        return "\n".join(lines) + "\n"
