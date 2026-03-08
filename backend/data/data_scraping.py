# pip install openmeteo-requests requests-cache retry-requests pandas

import openmeteo_requests
import requests_cache
import requests
import pandas as pd
import numpy as np
from retry_requests import retry
import os
import time
from datetime import datetime

# --- Client Setup ---
cache_session = requests_cache.CachedSession('.cache', expire_after=-1)
retry_session = retry(cache_session, retries=5, backoff_factor=0.2)
openmeteo = openmeteo_requests.Client(session=retry_session)

STATIONS = [
    {"name": "PhuYen_BaRiver",    "lat": 13.0955, "lon": 109.0825},
    {"name": "PhuYen_KyLo",       "lat": 13.3400, "lon": 109.0300},
    {"name": "BinhDinh_KonRiver", "lat": 14.1600, "lon": 108.7500},
    {"name": "KhanhHoa_CaiRiver", "lat": 12.2388, "lon": 108.9900},
    {"name": "GiaLai_BaRiverUp",  "lat": 13.9833, "lon": 108.4500},
]

START_DATE = "2020-01-01"
END_DATE   = "2025-12-31"

# 1. HYDROLOGY — River Discharge (Flood API)
def fetch_river_discharge(station):
    params = {
        "latitude": station["lat"],
        "longitude": station["lon"],
        "daily": "river_discharge",
        "start_date": START_DATE,
        "end_date": END_DATE,
    }
    r = openmeteo.weather_api("https://flood-api.open-meteo.com/v1/flood", params=params)[0]
    daily = r.Daily()
    return pd.DataFrame({
        "date": pd.date_range(
            start=pd.to_datetime(daily.Time(), unit="s", utc=True),
            end=pd.to_datetime(daily.TimeEnd(), unit="s", utc=True),
            freq=pd.Timedelta(seconds=daily.Interval()),
            inclusive="left"
        ),
        "river_discharge_m3s": daily.Variables(0).ValuesAsNumpy(),
    })

# 2. PRECIPITATION + TEMPERATURE + EVAPOTRANSPIRATION (Archive API)
def fetch_weather(station):
    params = {
        "latitude": station["lat"],
        "longitude": station["lon"],
        "daily": [
            "precipitation_sum",            # total daily rainfall mm
            "rain_sum",                     # rain only (excl. snow)
            "precipitation_hours",          # how many hours it rained
            "temperature_2m_max",
            "temperature_2m_min",
            "windspeed_10m_max",            # strong winds = storm events
            "et0_fao_evapotranspiration",   # evapotranspiration
        ],
        "start_date": START_DATE,
        "end_date": END_DATE,
    }
    r = openmeteo.weather_api("https://archive-api.open-meteo.com/v1/archive", params=params)[0]
    daily = r.Daily()
    cols = [
        "precipitation_mm", "rain_mm", "precipitation_hours",
        "temp_max", "temp_min", "windspeed_max", "evapotranspiration_mm"
    ]
    data = {"date": pd.date_range(
        start=pd.to_datetime(daily.Time(), unit="s", utc=True),
        end=pd.to_datetime(daily.TimeEnd(), unit="s", utc=True),
        freq=pd.Timedelta(seconds=daily.Interval()),
        inclusive="left"
    )}
    for i, col in enumerate(cols):
        data[col] = daily.Variables(i).ValuesAsNumpy()
    return pd.DataFrame(data)

# 3. SOIL MOISTURE (Archive API — separate call, different variable set)
def fetch_soil_moisture_nasa(station: dict) -> pd.DataFrame:
    """
    Fetch soil moisture from NASA POWER API.
    GWETTOP  = surface soil wetness (0-1 scale)
    GWETROOT = root zone soil wetness (0-1 scale)  
    GWETPROF = profile soil moisture (0-1 scale)
    """
    base_url = "https://power.larc.nasa.gov/api/temporal/daily/point"
    
    params = {
        "parameters": "GWETTOP,GWETROOT,GWETPROF",
        "community": "AG",               # Agroclimatology community
        "longitude": station["lon"],
        "latitude": station["lat"],
        "start": "20200101",             # YYYYMMDD format
        "end": "20251231",
        "format": "JSON",
        "time-standard": "UTC"
    }
    
    print(f"   🌍 Fetching NASA POWER soil moisture for {station['name']}...")
    response = requests.get(base_url, params=params, timeout=60)
    response.raise_for_status()
    
    data = response.json()
    
    # Navigate the NASA POWER JSON structure
    properties = data["properties"]["parameter"]
    
    gwettop  = properties["GWETTOP"]   # surface
    gwetroot = properties["GWETROOT"]  # root zone
    gwetprof = properties["GWETPROF"]  # deep profile
    
    rows = []
    for date_str in gwettop.keys():
        rows.append({
            "date": pd.to_datetime(date_str, format="%Y%m%d"),
            "soil_moisture_surface": gwettop[date_str],
            "soil_moisture_rootzone": gwetroot[date_str],
            "soil_moisture_profile": gwetprof[date_str],
        })
    
    df = pd.DataFrame(rows)
    
    # NASA uses -999 for missing values
    df.replace(-999, pd.NA, inplace=True)
    
    # Composite saturation index (weighted — surface matters most for flooding)
    df["soil_saturation_index"] = (
        df["soil_moisture_surface"]  * 0.5 +
        df["soil_moisture_rootzone"] * 0.3 +
        df["soil_moisture_profile"]  * 0.2
    )
    
    nulls = df[["soil_moisture_surface","soil_moisture_rootzone","soil_moisture_profile"]].isna().sum().sum()
    print(f"   ✅ Soil moisture: {len(df)} rows, {nulls} nulls")
    return df

# 4. MASTER SCRAPER — runs all 3, merges, engineers features
def engineer_features(df):
    df = df.sort_values("date")

    # Antecedent rainfall (how saturated is the ground over past N days)
    for window in [3, 7, 14]:
        df[f"precip_{window}day"] = df["precipitation_mm"].rolling(window).sum()

    # Discharge trend
    df["discharge_3day_avg"]  = df["river_discharge_m3s"].rolling(3).mean()
    df["discharge_7day_avg"]  = df["river_discharge_m3s"].rolling(7).mean()
    df["discharge_change_1d"] = df["river_discharge_m3s"].diff(1)   # rate of rise
    df["discharge_change_3d"] = df["river_discharge_m3s"].diff(3)

    # Discharge anomaly vs historical mean for that calendar month
    df["month"] = df["date"].dt.month
    monthly_mean = df.groupby("month")["river_discharge_m3s"].transform("mean")
    df["discharge_anomaly"] = df["river_discharge_m3s"] - monthly_mean

    # Effective rainfall (rainfall minus evapotranspiration = actual runoff potential)
    df["effective_rainfall"] = df["precipitation_mm"] - df["evapotranspiration_mm"]

    # Composite soil saturation index
    moisture_cols = ["soil_moisture_0cm", "soil_moisture_1cm", "soil_moisture_3cm", "soil_moisture_9cm"]
    if all(c in df.columns for c in moisture_cols):
        df["soil_saturation_index"] = df[moisture_cols].mean(axis=1)

    return df

def scrape_station(station):
    print(f"\n🔄 {station['name']}")

    try:
        df_discharge = fetch_river_discharge(station)
        df_discharge["date"] = pd.to_datetime(df_discharge["date"]).dt.tz_localize(None).dt.normalize()
        print(f"   ✅ Discharge: {len(df_discharge)} rows")
    except Exception as e:
        print(f"   ❌ Discharge failed: {e}")
        df_discharge = pd.DataFrame()

    try:
        df_weather = fetch_weather(station)
        df_weather["date"] = pd.to_datetime(df_weather["date"]).dt.tz_localize(None).dt.normalize()
        print(f"   ✅ Weather: {len(df_weather)} rows")
    except Exception as e:
        print(f"   ❌ Weather failed: {e}")
        df_weather = pd.DataFrame()

    try:
        df_soil = fetch_soil_moisture_nasa(station)
        df_soil["date"] = pd.to_datetime(df_soil["date"]).dt.normalize()
        time.sleep(2)
    except Exception as e:
        print(f"   ❌ Soil failed: {e}")
        df_soil = pd.DataFrame()

    # Merge all on date
    df = df_discharge
    if not df_weather.empty:
        df = pd.merge(df, df_weather, on="date", how="left")
    if not df_soil.empty:
        df = pd.merge(df, df_soil, on="date", how="left")

    df["station"] = station["name"]
    df["lat"]     = station["lat"]
    df["lon"]     = station["lon"]
    df = engineer_features(df)

    file_path = f"data/processed/stations/{station['name']}_full.csv"
    os.makedirs("data/processed/stations", exist_ok=True)
    df.to_csv(file_path, index=False)
    print(f"   💾 Saved {len(df)} rows × {len(df.columns)} cols → {file_path}")
    return df

# --- Run ---
all_dfs = []
for station in STATIONS:
    df = scrape_station(station)
    if df is not None and not df.empty:
        all_dfs.append(df)

if all_dfs:
    master = pd.concat(all_dfs, ignore_index=True)
    master.to_csv("data/processed/ALL_REGIONS_MASTER.csv", index=False)
    print(f"\nMaster dataset ready: {len(master)} rows × {len(master.columns)} features")
    print(master.dtypes)