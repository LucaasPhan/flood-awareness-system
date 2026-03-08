import requests
import os

os.makedirs("data", exist_ok=True)

API_KEY = "978f35e8c07ee5e11574f6440de835a1"

params = {
    "demtype":      "SRTMGL3",  # 90m, or use COP30 for 30m
    "south":        11.5,
    "north":        15.0,
    "west":         107.5,
    "east":         110.0,
    "outputFormat": "GTiff",
    "API_Key":      API_KEY
}

print("⬇️ Downloading...")
r = requests.get(
    "https://portal.opentopography.org/API/globaldem",
    params=params,
    timeout=300,
    stream=True
)
r.raise_for_status()

with open("data/dem_vietnam.tif", "wb") as f:
    for chunk in r.iter_content(chunk_size=8192):
        f.write(chunk)

print("✅ DEM saved → data/dem_vietnam.tif")