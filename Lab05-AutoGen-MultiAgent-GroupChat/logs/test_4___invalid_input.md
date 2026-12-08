# Test 4 - Invalid input

**Task:** Calculate the Cpk for machine M9.

**Status:** needs_input  
**Stop reason:** Functional termination condition met  
**Messages:** 2  
**Time:** 0.6 s

## Conversation

### [1] user

Calculate the Cpk for machine M9.

Available data files (inside the Executor's working folder):
- data/shaft_diameters.csv: 300 rows, columns ['sample_id', 'timestamp', 'machine_id', 'shift', 'operator', 'diameter_mm'], machines ['M1', 'M2', 'M3']
- data/test_messy_M1.csv: 40 rows, columns ['sample_id', 'timestamp', 'machine_id', 'shift', 'operator', 'diameter_mm'], machines ['M1']
Measurement column: diameter_mm (mm). Nominal diameter 25.00 mm.

### [2] Analyst

MISSING INPUT  
Machine M9 is not present in any of the available data files (only M1, M2, and M3 exist). To compute Cpk we need data for the specified machine and the specification limits (LSL/USL) or at least the nominal and tolerance values. Please provide a valid machine ID and the required specification limits.

## Final response

More information is needed: Machine M9 is not present in any of the available data files (only M1, M2, and M3 exist). To compute Cpk we need data for the specified machine and the specification limits (LSL/USL) or at least the nominal and tolerance values. Please provide a valid machine ID and the required specification limits.
