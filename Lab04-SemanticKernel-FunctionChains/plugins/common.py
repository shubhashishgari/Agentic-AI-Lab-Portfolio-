"""Shared constants and helpers for the QualityLens plugins.

Every function in the chain takes a JSON string and returns a JSON string.
Each step adds its own section and carries the earlier sections forward, so
the output of one function is a complete input for the next one, and every
intermediate result can be saved and inspected.
"""
import json

# Control chart constants for an Individuals and Moving Range (I-MR) chart,
# where each moving range is taken over 2 consecutive points.
D2 = 1.128      # converts the average moving range into a standard deviation
D4 = 3.267      # upper limit factor for the moving range chart

MIN_POINTS = 10          # fewer points than this: limits cannot be estimated sensibly
PRELIMINARY_BELOW = 25   # fewer points than this: limits are only preliminary
CAPABLE_CPK = 1.33       # common industry rule of thumb
MARGINAL_CPK = 1.00


class PluginInputError(ValueError):
    """Raised when a plugin receives input it cannot work with.

    The message is written for the user, saying what is wrong and how to fix it.
    """


def to_json(data):
    return json.dumps(data, indent=2)


def from_json(text, expected_stage, function_name):
    """Parse the JSON passed in from the previous step and check it came from the right one."""
    if not isinstance(text, str) or not text.strip():
        raise PluginInputError(f"{function_name} received empty input.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as err:
        raise PluginInputError(f"{function_name} expected JSON from the previous step: {err.msg}.") from err
    if not isinstance(data, dict) or data.get("stage") not in expected_stage:
        got = data.get("stage") if isinstance(data, dict) else type(data).__name__
        raise PluginInputError(
            f"{function_name} expects output from the '{' or '.join(expected_stage)}' step, "
            f"but received '{got}'. Check the order of the function chain."
        )
    return data
