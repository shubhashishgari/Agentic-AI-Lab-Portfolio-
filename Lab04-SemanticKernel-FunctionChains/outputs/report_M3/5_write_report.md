# Shift quality report: machine M3

**Verdict:** Not assessed: the process is unstable, so Cpk is not valid yet

Source: `shaft_diameters.csv` | Spec: 24.95 to 25.05 mm

## 1. Data cleaning
100 rows read, 99 kept, 1 removed.
- M3-046: `25.15` (gross error: 0.1453 mm from the median, more than the tolerance width (0.10 mm))

## 2. Stability (Individuals and Moving Range chart)
Centre line 25.00571 mm, control limits 24.97303 to 25.0384 mm, MR-bar 0.01229 mm.
In control: **no** (8 signal(s): Rule 1, Rule 2, Rule 3)
- M3-044 = 25.0016 mm, Rule 2: 8 points in a row below centre
- M3-071 = 25.0022 mm, Rule 2: 8 points in a row below centre
- M3-074 = 25.027 mm, Rule 3: 6 points steadily increasing
- M3-079 = 25.0307 mm, Rule 2: 8 points in a row above centre
- M3-092 = 25.0542 mm, Rule 1: outside control limits
- M3-094 = 25.0412 mm, Rule 1: outside control limits
- M3-095 = 25.0314 mm, Rule 2: 8 points in a row above centre
- M3-100 = 25.0427 mm, Rule 1: outside control limits

## 3. Capability
Mean 25.00571 mm (+0.0057 from centre), Cp 1.53, Cpk not valid (would be 1.35 if stable), 1 reading(s) out of spec.

## 4. Recommended actions
1. Check the 1 removed reading(s) at the source: gauge, data entry or file export.
2. A steady trend points to tool wear or warm-up: inspect the tool and set a wear-offset schedule.
3. A run on one side of the centre points to a shift: check the last setup, tool change or material lot.
4. Investigate each point outside the control limits before trusting any capability figure.
