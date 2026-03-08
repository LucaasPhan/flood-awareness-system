import pandas as pd
import numpy as np

df = pd.read_csv("data/processed/FINAL_DATASET.csv")

# PHYSICAL THRESHOLDS (based on Vietnam hydrology standards)

# Discharge thresholds — relative to each station's historical behavior
discharge_p75  = df.groupby("station")["river_discharge_m3s"].transform(lambda x: x.quantile(0.75))
discharge_p90  = df.groupby("station")["river_discharge_m3s"].transform(lambda x: x.quantile(0.90))
discharge_p95  = df.groupby("station")["river_discharge_m3s"].transform(lambda x: x.quantile(0.95))

# Rainfall thresholds (mm) — Vietnam MARD flood warning standards
PRECIP_WATCH   = 50    # mm over 3 days
PRECIP_WARNING = 100   # mm over 3 days
PRECIP_DANGER  = 200   # mm over 3 days

# Soil saturation thresholds (0-1 scale)
SOIL_WET       = 0.70
SOIL_SATURATED = 0.85

# SCORE EACH CONDITION (0 = normal, 1 = extreme)

# Discharge score
df["score_discharge"] = np.select(
    [
        df["river_discharge_m3s"] >= discharge_p95,
        df["river_discharge_m3s"] >= discharge_p90,
        df["river_discharge_m3s"] >= discharge_p75,
    ],
    [3, 2, 1],
    default=0
)

# Rainfall score
df["score_precip"] = np.select(
    [
        df["precip_3day"] >= PRECIP_DANGER,
        df["precip_3day"] >= PRECIP_WARNING,
        df["precip_3day"] >= PRECIP_WATCH,
    ],
    [3, 2, 1],
    default=0
)

# Soil moisture score
df["score_soil"] = np.select(
    [
        df["soil_saturation_index"] >= SOIL_SATURATED,
        df["soil_saturation_index"] >= SOIL_WET,
    ],
    [2, 1],
    default=0
)

# Discharge trend score (rapid rise = more dangerous)
df["score_discharge_rise"] = np.select(
    [
        df["discharge_change_1d"] >= discharge_p90 * 0.50,  # rising > 50% of p90 in 1 day
        df["discharge_change_1d"] >= discharge_p90 * 0.25,  # rising > 25% of p90 in 1 day
    ],
    [2, 1],
    default=0
)

# Elevation penalty (low elevation = more flood prone)
df["score_elevation"] = np.select(
    [
        df["elevation_m"] < 10,
        df["elevation_m"] < 50,
        df["elevation_m"] < 100,
    ],
    [2, 1, 0],
    default=0
)

# COMPOSITE FLOOD SCORE → RISK TIER
# Max possible score = 3+3+2+2+2 = 12
df["flood_composite_score"] = (
    df["score_discharge"]      * 0.35 +   # most important
    df["score_precip"]         * 0.30 +   # second most important
    df["score_soil"]           * 0.15 +   # ground saturation
    df["score_discharge_rise"] * 0.15 +   # rate of rise
    df["score_elevation"]      * 0.05     # terrain susceptibility
)

# Normalize to 0-1
max_score = 3*0.35 + 3*0.30 + 2*0.15 + 2*0.15 + 2*0.05
df["flood_severity_score"] = (df["flood_composite_score"] / max_score).clip(0, 1)

# Risk tier
df["flood_risk_tier"] = pd.cut(
    df["flood_severity_score"],
    bins  =[0,   0.25,    0.50,      0.75,   1.01],
    labels=["Safe", "Watch", "Warning", "Danger"]
)

# VERIFY
print("Risk tier distribution:")
print(df["flood_risk_tier"].value_counts())
print(f"\nSeverity score stats:\n{df['flood_severity_score'].describe()}")

# Sanity check — Oct/Nov should have more warnings (monsoon season)
print("\nAvg severity by month:")
print(df.groupby("month")["flood_severity_score"].mean().round(3))

# Drop rows where target still null (warmup rows)
df = df.dropna(subset=["flood_severity_score", "flood_risk_tier"])

df.to_csv("data/processed/FINAL_DATASET.csv", index=False)
print(f"\n✅ Saved {len(df)} rows with threshold-based targets")