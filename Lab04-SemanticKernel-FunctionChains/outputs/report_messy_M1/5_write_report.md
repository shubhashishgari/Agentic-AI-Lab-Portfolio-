# Shift quality report: machine M1

**Verdict:** Capable

Source: `test_messy_M1.csv` | Spec: 24.95 to 25.05 mm

## 1. Data cleaning
40 rows read, 35 kept, 5 removed.
- M1-004: `` (missing or not a number)
- M1-010: `n/a` (missing or not a number)
- M1-016: `-25.003` (impossible value (zero or negative))
- M1-023: `250.02` (gross error: 225.0181 mm from the median, more than the tolerance width (0.10 mm))
- M1-031: `2.5011` (gross error: 22.5008 mm from the median, more than the tolerance width (0.10 mm))

## 2. Stability (Individuals and Moving Range chart)
Centre line 25.00059 mm, control limits 24.97532 to 25.02587 mm, MR-bar 0.0095 mm.
In control: **yes**

## 3. Capability
Mean 25.00059 mm (+0.0006 from centre), Cp 1.98, Cpk 1.96, 0 reading(s) out of spec.

## 4. Recommended actions
1. Check the 5 removed reading(s) at the source: gauge, data entry or file export.
2. Process is stable and capable: keep the current settings and continue routine charting.
