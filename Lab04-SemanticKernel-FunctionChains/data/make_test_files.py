"""
Creates the small test files used to check validation and error handling.

The main dataset, shaft_diameters.csv, is reused from Lab 3 (300 shaft
diameters from three CNC lathes, spec 25.00 +/- 0.05 mm).

Test files made here:
  test_messy_M1.csv       40 readings from M1 with five bad values injected:
                          a blank, the text "n/a", a negative number and two
                          decimal-slip typos (250.02 and 2.5011)
  test_wrong_column.csv   the diameter column is named "diameter" instead of "diameter_mm"
  test_too_few.csv        only 6 readings, too few for control limits
  test_constant.csv       30 identical readings, so there is no variation

Run from the Lab04 folder:  python data/make_test_files.py
"""
from pathlib import Path

import pandas as pd

DATA = Path(__file__).parent
df = pd.read_csv(DATA / "shaft_diameters.csv")

messy = df[df.machine_id == "M1"].head(40).copy().reset_index(drop=True)
messy["diameter_mm"] = messy["diameter_mm"].astype(object)
messy.loc[3, "diameter_mm"] = ""          # missing value
messy.loc[9, "diameter_mm"] = "n/a"       # text instead of a number
messy.loc[15, "diameter_mm"] = -25.003    # physically impossible
messy.loc[22, "diameter_mm"] = 250.02     # decimal point slipped one place
messy.loc[30, "diameter_mm"] = 2.5011     # decimal point slipped the other way
messy.to_csv(DATA / "test_messy_M1.csv", index=False)

df.head(20).rename(columns={"diameter_mm": "diameter"}).to_csv(DATA / "test_wrong_column.csv", index=False)
df[df.machine_id == "M2"].head(6).to_csv(DATA / "test_too_few.csv", index=False)

constant = df[df.machine_id == "M1"].head(30).copy()
constant["diameter_mm"] = 25.0
constant.to_csv(DATA / "test_constant.csv", index=False)

print("Test files written to", DATA)
