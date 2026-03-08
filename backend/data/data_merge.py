import numpy as np
import rasterio
import pandas as pd
from pysheds.grid import Grid
from rasterio.transform import rowcol

# 1. COMPUTE TERRAIN FEATURES
def compute_terrain_features(dem_path: str):
    grid = Grid.from_raster(dem_path)
    dem  = grid.read_raster(dem_path)

    # Fill pits and depressions
    pit_filled  = grid.fill_pits(dem)
    flooded_dem = grid.fill_depressions(pit_filled)
    inflated    = grid.resolve_flats(flooded_dem)

    # Flow direction and accumulation
    fdir     = grid.flowdir(inflated)
    flow_acc = grid.accumulation(fdir)

    # Slope (rise/run)
    with rasterio.open(dem_path) as src:
        dem_array = src.read(1).astype(float)
        res       = src.res[0]  # pixel size in degrees

    # Convert to meters (~111km per degree)
    res_m = res * 111000
    dy, dx = np.gradient(dem_array, res_m)
    slope  = np.degrees(np.arctan(np.sqrt(dx**2 + dy**2)))

    # TWI = ln(flow_accumulation / tan(slope_radians))
    slope_rad = np.radians(slope)
    tan_slope = np.tan(slope_rad)
    tan_slope[tan_slope < 0.001] = 0.001  # avoid division by zero
    flow_acc_array = np.array(flow_acc)
    flow_acc_array[flow_acc_array < 1] = 1
    twi = np.log(flow_acc_array / tan_slope)

    print("✅ Terrain features computed: slope, TWI, flow accumulation")
    return dem_array, slope, twi, flow_acc_array

# 2. EXTRACT AT STATION POINTS
def extract_static_features(dem_path: str, dem, slope, twi, flow_acc, stations: list) -> pd.DataFrame:
    rows = []
    with rasterio.open(dem_path) as src:
        for station in stations:
            lat, lon = station["lat"], station["lon"]
            row, col = rowcol(src.transform, lon, lat)
            try:
                rows.append({
                    "station":           station["name"],
                    "lat":               lat,
                    "lon":               lon,
                    "elevation_m":       float(dem[row, col]),
                    "slope_deg":         float(slope[row, col]),
                    "twi":               float(twi[row, col]),
                    "flow_accumulation": float(flow_acc[row, col]),
                    "river_proximity":   float(np.log1p(flow_acc[row, col])),
                })
                print(f"   {station['name']}: elev={float(dem[row,col]):.1f}m, TWI={float(twi[row,col]):.2f}")
            except IndexError:
                print(f"   ⚠️ {station['name']} outside DEM bounds")

    return pd.DataFrame(rows)

# 3. MERGE INTO MASTER
def build_final_dataset(master_csv: str, static_df: pd.DataFrame, output_csv: str) -> pd.DataFrame:
    master = pd.read_csv(master_csv)
    df = pd.merge(master, static_df, on=["station", "lat", "lon"], how="left")

    # ── Feature Engineering on merged data ──────────────────────

    # Flood risk composite (pre-model heuristic, useful as a feature too)
    df["discharge_x_precip"] = df["river_discharge_m3s"] * df["precipitation_mm"]
    df["saturated_soil_x_rain"] = df["soil_saturation_index"] * df["precip_3day"]
    df["low_elevation_flag"] = (df["elevation_m"] < 50).astype(int)
    df["high_twi_flag"] = (df["twi"] > df["twi"].quantile(0.75)).astype(int)

    # ── Target Variable ──────────────────────────────────────────
    # Flood severity score (0.0 - 1.0) used as probability proxy
    discharge_threshold = df.groupby("station")["river_discharge_m3s"].transform(
        lambda x: x.quantile(0.90)
    )
    df["flood_severity_score"] = (
        (df["river_discharge_m3s"] / discharge_threshold).clip(0, 2) * 0.40 +
        (df["precip_7day"] / df["precip_7day"].quantile(0.95)).clip(0, 1) * 0.25 +
        df["soil_saturation_index"].clip(0, 1) * 0.20 +
        (1 - (df["elevation_m"] / df["elevation_m"].quantile(0.95)).clip(0, 1)) * 0.10 +
        (df["twi"] / df["twi"].quantile(0.95)).clip(0, 1) * 0.05
    ).clip(0, 1)

    # Flood risk tier (for display to user)
    df["flood_risk_tier"] = pd.cut(
        df["flood_severity_score"],
        bins=[0, 0.30, 0.60, 0.85, 1.0],
        labels=["Safe", "Watch", "Warning", "Danger"]
    )

    df.to_csv(output_csv, index=False)
    print(f"\n✅ Final dataset: {len(df)} rows × {len(df.columns)} cols")
    print(f"   Risk distribution:\n{df['flood_risk_tier'].value_counts()}")
    return df

# RUN
STATIONS = [
    {"name": "PhuYen_BaRiver",    "lat": 13.0955, "lon": 109.0825},
    {"name": "PhuYen_KyLo",       "lat": 13.3400, "lon": 109.0300},
    {"name": "BinhDinh_KonRiver", "lat": 14.1600, "lon": 108.7500},
    {"name": "KhanhHoa_CaiRiver", "lat": 12.2388, "lon": 108.9900},
    {"name": "GiaLai_BaRiverUp",  "lat": 13.9833, "lon": 108.4500},
]

dem, slope, twi, flow_acc = compute_terrain_features("data/dem_vietnam.tif")

df_static = extract_static_features(
    "data/dem_vietnam.tif", dem, slope, twi, flow_acc, STATIONS
)
print("\nStatic features:")
print(df_static)

df_final = build_final_dataset(
    "data/processed/ALL_REGIONS_MASTER.csv",
    df_static,
    "data/processed/FINAL_DATASET.csv"
)