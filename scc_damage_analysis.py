"""
Social Cost of Carbon — Damage Cost Breakdown
=============================================
Uses electricity-sector CO2 emissions from all available simulation frameworks
(OSeMOSYS; GCAM and MESSAGEix added when results are ready) to compute annual
damage costs by category for each SSP × region × year (2020–2045).

SCC trajectories
----------------
Central values from IPCC AR6 WG3 Chapter 2 synthesis, calibrated to SSP
warming trajectories. Real growth rate 2.5 %/yr (consistent with DICE-2023R).

  Scenario   2020 SCC  Rationale
  SSP1-1.9   $130/t    Low-end; steep early mitigation limits future exposure
  SSP2-4.5   $190/t    Central US EPA (2023) estimate
  SSP3-7.0   $310/t    High warming → convex damage acceleration
  SSP4-6.0   $260/t    Regional inequality amplifies vulnerability in poor regions
  SSP5-8.5   $420/t    Highest warming path; tail-risk damages dominant

Damage category weights
-----------------------
Derived from META-2021 (Dietz et al.), FUND 3.9, and IPCC AR6 WG2 Ch.16:

  Category              Weight   Key driver
  Agriculture           17 %     Crop yield loss, shifting zones
  Human Health          28 %     Heat mortality, vector diseases, air quality
  Water Resources       16 %     Drought frequency, flood damage, scarcity
  Coastal / SLR         11 %     Inundation, storm surge, saline intrusion
  Ecosystems            13 %     Habitat loss, fishery decline, ES erosion
  Energy Systems        10 %     Peak-cooling demand, infrastructure heat stress
  Other                  5 %     Conflict, migration, productivity

Scope
-----
Only electricity-sector CO2 is monetised here — the narrowest scope consistent
with the tvp_dbio framework. Full-economy SCC would add industry, transport,
agriculture, and LULUCF emissions (typically 4–6× larger for Africa/LATAM).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).parent
OSEMOSYS_CSV   = ROOT / "osemosys/results/iamc_all_scenarios.csv"
GCAM_CSV       = ROOT / "gcam/results/iamc_all_scenarios.csv"
MESSAGEIX_CSV  = ROOT / "messageix/results/iamc_all_scenarios.csv"
OUT_CSV        = ROOT / "results_scc_damage.csv"
OUT_CSV.parent.mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# SCC parameters
# ---------------------------------------------------------------------------
# Base SCC (2020 USD / tonne CO2) by scenario
SCC_BASE: dict[str, float] = {
    "SSP1-1.9": 130.0,
    "SSP2-4.5": 190.0,
    "SSP3-7.0": 310.0,
    "SSP4-6.0": 260.0,
    "SSP5-8.5": 420.0,
}

# Real SCC growth rate per year (DICE-2023R: ~2.5 %/yr at 2.5 % discount rate)
SCC_GROWTH_RATE = 0.025
SCC_BASE_YEAR   = 2020

# Damage category weights (must sum to 1.0)
DAMAGE_WEIGHTS: dict[str, float] = {
    "Agriculture":      0.17,
    "Human Health":     0.28,
    "Water Resources":  0.16,
    "Coastal / SLR":    0.11,
    "Ecosystems":       0.13,
    "Energy Systems":   0.10,
    "Other":            0.05,
}
assert abs(sum(DAMAGE_WEIGHTS.values()) - 1.0) < 1e-9, "Weights must sum to 1"

# Analysis years (stop below 2050)
YEARS = [2020, 2025, 2030, 2035, 2040, 2045]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def scc(scenario: str, year: int) -> float:
    """Return SCC (USD / tCO2) for a given scenario and year."""
    base = SCC_BASE[scenario]
    return base * (1 + SCC_GROWTH_RATE) ** (year - SCC_BASE_YEAR)


def load_emissions(csv_path: Path, model_label: str) -> pd.DataFrame | None:
    """Load aggregate electricity CO2 from an IAMC CSV, return long-form df."""
    if not csv_path.exists():
        return None
    df = pd.read_csv(csv_path)
    # Keep only aggregate electricity CO2 (not sub-tech breakdowns)
    mask = df["variable"] == "Emissions|CO2|Energy|Supply|Electricity"
    df = df[mask & df["year"].isin(YEARS)].copy()
    if df.empty:
        return None
    df["model_label"] = model_label
    # Ensure value is Mt CO2/yr
    assert (df["unit"] == "Mt CO2/yr").all(), f"Unexpected unit in {csv_path}"
    return df[["model_label", "scenario", "region", "year", "value"]].rename(
        columns={"value": "co2_mt"}
    )


def build_damage_table(em: pd.DataFrame) -> pd.DataFrame:
    """Given emissions df, compute annual damage cost by category."""
    rows = []
    for _, r in em.iterrows():
        sc  = r["scenario"]
        yr  = int(r["year"])
        co2 = r["co2_mt"]          # Mt CO2/yr

        s = scc(sc, yr)            # USD / tCO2
        # Total damage: Mt CO2/yr × 1e6 t/Mt × USD/t = USD/yr; convert to B USD
        total_B = co2 * 1e6 * s / 1e9  # billion USD / yr

        for cat, w in DAMAGE_WEIGHTS.items():
            rows.append({
                "model":    r["model_label"],
                "scenario": sc,
                "region":   r["region"],
                "year":     yr,
                "scc_usd_per_tco2":   round(s, 1),
                "co2_mt_per_yr":      round(co2, 2),
                "total_damage_B_usd": round(total_B, 3),
                "damage_category":    cat,
                "weight_pct":         round(w * 100, 1),
                "category_damage_B":  round(total_B * w, 3),
            })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------
frames = []

osemosys_em = load_emissions(OSEMOSYS_CSV, "OSeMOSYS|tz-osemosys")
if osemosys_em is not None:
    frames.append(osemosys_em)
    print(f"[OK]      OSeMOSYS : {len(osemosys_em)} emission rows")
else:
    print("[MISSING] OSeMOSYS : run osemosys/run_simulation.py first")

gcam_em = load_emissions(GCAM_CSV, "GCAM|pygcam")
if gcam_em is not None:
    frames.append(gcam_em)
    print(f"[OK]      GCAM     : {len(gcam_em)} emission rows")
else:
    print("[PENDING] GCAM     : gcamdata XML generation still running")

messageix_em = load_emissions(MESSAGEIX_CSV, "MESSAGEix|message-ix")
if messageix_em is not None:
    frames.append(messageix_em)
    print(f"[OK]      MESSAGEix: {len(messageix_em)} emission rows")
else:
    print("[PENDING] MESSAGEix: requires GAMS license + Zenodo snapshot solve")

if not frames:
    print("\nNo results available. Run simulations first.")
    sys.exit(1)

all_em = pd.concat(frames, ignore_index=True)
damage = build_damage_table(all_em)

# ---------------------------------------------------------------------------
# Save full output
# ---------------------------------------------------------------------------
damage.to_csv(OUT_CSV, index=False)
print(f"\nFull table → {OUT_CSV}  ({len(damage)} rows)\n")

# ---------------------------------------------------------------------------
# Display: pivot by damage category for each scenario × model
# ---------------------------------------------------------------------------
REGION_ORDER    = ["Africa", "Asia", "Europe", "LATAM"]
SCENARIO_ORDER  = ["SSP1-1.9", "SSP2-4.5", "SSP3-7.0", "SSP4-6.0", "SSP5-8.5"]
CATEGORY_ORDER  = list(DAMAGE_WEIGHTS.keys())

def show_pivot(model_label: str, region: str) -> None:
    sub = damage[
        (damage["model"]  == model_label) &
        (damage["region"] == region)
    ]
    if sub.empty:
        return

    pivot = sub.pivot_table(
        index="damage_category",
        columns=["scenario", "year"],
        values="category_damage_B",
        aggfunc="sum",
    )
    # Re-order index and columns
    pivot = pivot.reindex(CATEGORY_ORDER)
    pivot = pivot.reindex(
        columns=pd.MultiIndex.from_product([SCENARIO_ORDER, YEARS]),
        level=[0, 1],
    )
    # Drop columns that are all-NaN (scenario not present for this model)
    pivot = pivot.dropna(axis=1, how="all")

    print("=" * 110)
    print(f"  MODEL: {model_label}   REGION: {region}")
    print(f"  Annual damage cost by category (billion USD 2020)   [electricity CO2 only]")
    print("=" * 110)
    # Print header: scenario blocks
    sc_years = list(pivot.columns)
    current_sc = None
    header1, header2 = "  Category         ", "  ─────────────────"
    for sc, yr in sc_years:
        label = sc if sc != current_sc else " " * len(sc)
        current_sc = sc
        header1 += f"  {yr:4d} "
        header2 += "──────"
    print(header1)
    print(header2)
    for cat in CATEGORY_ORDER:
        if cat not in pivot.index:
            continue
        line = f"  {cat:<17s}"
        for sc, yr in sc_years:
            val = pivot.loc[cat, (sc, yr)]
            line += f"  {val:5.2f}" if not np.isnan(val) else "      "
        print(line)
    print(header2)
    # Totals row
    line = f"  {'TOTAL':<17s}"
    for sc, yr in sc_years:
        col_total = sub[
            (sub["scenario"] == sc) & (sub["year"] == yr)
        ]["category_damage_B"].sum()
        line += f"  {col_total:5.2f}"
    print(line)
    print()


# Per-model SCC schedule
print("─" * 80)
print("SCC SCHEDULE (USD 2020 / tCO2)  —  2.5 %/yr real growth from 2020 base")
print("─" * 80)
hdr = f"  {'Scenario':<12}"
for yr in YEARS:
    hdr += f"  {yr:4d}"
print(hdr)
print("  " + "─" * 12 + ("──────" * len(YEARS)))
for sc in SCENARIO_ORDER:
    row = f"  {sc:<12}"
    for yr in YEARS:
        row += f"  {scc(sc, yr):4.0f}"
    print(row)
print()

# CO2 emissions summary before damage split
print("─" * 80)
print("CO2 EMISSIONS  (Mt CO2/yr)  —  Electricity sector only")
print("─" * 80)
for mdl in all_em["model_label"].unique():
    sub = all_em[all_em["model_label"] == mdl]
    pivot_em = sub.pivot_table(
        index="region",
        columns=["scenario", "year"],
        values="co2_mt",
        aggfunc="sum",
    ).reindex(REGION_ORDER)
    pivot_em = pivot_em.reindex(
        columns=pd.MultiIndex.from_product([SCENARIO_ORDER, YEARS]),
        level=[0, 1],
    ).dropna(axis=1, how="all")

    print(f"\n  {mdl}")
    sc_years = list(pivot_em.columns)
    prev_sc = None
    hdr_line = "  Region    "
    for sc, yr in sc_years:
        tag = sc[:5] if sc != prev_sc else "     "
        prev_sc = sc
        hdr_line += f"  {yr:4d}"
    print(hdr_line)
    for reg in REGION_ORDER:
        if reg not in pivot_em.index:
            continue
        line = f"  {reg:<10}"
        for sc, yr in sc_years:
            val = pivot_em.loc[reg, (sc, yr)]
            line += f"  {val:5.0f}" if not np.isnan(val) else "      "
        print(line)

print()

# Damage breakdown tables
for mdl_label in [e["model_label"] for e in frames[:1]]:  # OSeMOSYS first
    for reg in REGION_ORDER:
        show_pivot(mdl_label, reg)

# Cross-scenario total damage comparison (all models × all regions)
print("─" * 80)
print("TOTAL DAMAGE COST ACROSS ALL REGIONS  (billion USD 2020 / yr)")
print("─" * 80)
summary = (
    damage.groupby(["model", "scenario", "year"])["category_damage_B"]
    .sum()
    .reset_index()
    .rename(columns={"category_damage_B": "total_damage_B"})
)
pivot_sum = summary.pivot_table(
    index=["model", "scenario"],
    columns="year",
    values="total_damage_B",
)
pivot_sum = pivot_sum.reindex(columns=YEARS)
with pd.option_context("display.float_format", "{:8.1f}".format,
                        "display.width", 120,
                        "display.max_columns", 20):
    print(pivot_sum.to_string())
print()

# Model uncertainty note
n_models = all_em["model_label"].nunique()
if n_models == 1:
    print("NOTE: Only OSeMOSYS results available.")
    print("      GCAM    — gcamdata XML generation running in background; watcher")
    print("                will auto-launch run_simulation.py when complete.")
    print("      MESSAGEix — requires GAMS license + Zenodo snapshot solve.")
    print("      Re-run this script after each model completes to add its results.")
