"""Reference answers for the QualityLens test prompts.

Computed before testing so each Gemini answer could be checked against
known correct values. Uses X-bar and R chart constants for subgroups of 5.

Run: python ground_truth.py
"""
import numpy as np
from scipy.stats import norm

A2, D3, D4, D2 = 0.577, 0.0, 2.114, 2.326  # constants for n = 5


def analyse(name, data, lsl, usl):
    data = np.array(data)
    means = data.mean(axis=1)
    ranges = data.max(axis=1) - data.min(axis=1)
    grand_mean = means.mean()
    r_bar = ranges.mean()
    ucl, lcl = grand_mean + A2 * r_bar, grand_mean - A2 * r_bar
    sigma_within = r_bar / D2

    print(f"\n{name}")
    print("  subgroup means :", np.round(means, 3))
    print("  subgroup ranges:", np.round(ranges, 3))
    print(f"  grand mean {grand_mean:.4f}, R-bar {r_bar:.4f}")
    print(f"  X-bar limits {lcl:.4f} to {ucl:.4f}, R chart UCL {D4 * r_bar:.4f}")
    out = [i + 1 for i, m in enumerate(means) if m > ucl or m < lcl]
    print("  subgroups outside X-bar limits:", out or "none")
    print("  readings outside spec:", data[(data > usl) | (data < lsl)].tolist() or "none")

    cp = (usl - lsl) / (6 * sigma_within)
    cpk = min(usl - grand_mean, grand_mean - lsl) / (3 * sigma_within)
    print(f"  sigma (R-bar/d2) {sigma_within:.4f}, Cp {cp:.2f}, Cpk {cpk:.2f}"
          + ("  <- not valid, process unstable" if out else ""))

    # Overall (long-term) indices, used to check the extra numbers Gemini added in P3 v2
    flat = data.ravel()
    s = flat.std(ddof=1)
    pp = (usl - lsl) / (6 * s)
    ppk = min(usl - flat.mean(), flat.mean() - lsl) / (3 * s)
    ppm = (norm.sf((usl - grand_mean) / sigma_within) + norm.cdf((lsl - grand_mean) / sigma_within)) * 1e6
    print(f"  overall s {s:.4f}, Pp {pp:.2f}, Ppk {ppk:.2f}, expected ppm (within) {ppm:.1f}")
    print(f"  only {len(means)} subgroups: limits are preliminary" if len(means) < 20 else "")


p1 = [[20.01, 19.99, 20.00, 20.02, 19.98], [20.00, 20.01, 19.99, 20.00, 20.01],
      [20.02, 20.03, 20.01, 20.02, 20.03], [20.03, 20.04, 20.02, 20.03, 20.04],
      [20.04, 20.03, 20.05, 20.04, 20.03], [20.05, 20.04, 20.06, 20.05, 20.04]]

p3 = [[500.2, 499.1, 501.0, 500.4, 499.6], [499.8, 500.9, 500.1, 499.3, 500.6],
      [500.5, 499.7, 500.3, 501.1, 499.9], [499.4, 500.2, 500.8, 499.9, 500.1],
      [500.7, 499.5, 500.0, 500.6, 499.8], [500.1, 500.4, 499.2, 500.9, 500.3],
      [499.9, 500.6, 500.2, 499.5, 500.7], [500.3, 499.8, 500.5, 500.0, 499.4]]

if __name__ == "__main__":
    analyse("P1: shaft diameters, spec 20.00 +/- 0.05 mm", p1, 19.95, 20.05)
    analyse("P3: fill weights, spec 500 +/- 3 g", p3, 497.0, 503.0)
