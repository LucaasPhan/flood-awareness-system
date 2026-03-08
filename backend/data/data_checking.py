import pandas as pd
import os

script_dir = os.path.dirname(os.path.abspath(__file__))
data_path = os.path.join(script_dir, "processed", "FINAL_DATASET.csv")

df = pd.read_csv(data_path)

# Analyze distribution
print("--- Class Distribution per Station ---")
dist = pd.crosstab(df['station'], df['flood_risk_tier'], normalize='index') * 100
counts = pd.crosstab(df['station'], df['flood_risk_tier'])

# Combine for a clear view
summary = counts.copy()
for col in counts.columns:
    summary[f"{col}_%"] = dist[col].round(1)
    
print(summary)

# Check for "Blind Spots"
for station in df['station'].unique():
    station_data = df[df['station'] == station]
    if 'Danger' not in station_data['flood_risk_tier'].values:
        print(f"⚠️ Warning: Station {station} has NO 'Danger' events. Model cannot learn danger patterns here.")