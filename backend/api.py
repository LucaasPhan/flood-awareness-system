import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from src.flood_awareness_system import FloodAwarenessSystem

class EnvSettings(BaseModel):
    allowed_origins: str = Field(default_factory=lambda: os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,https://flood-awareness.vercel.app"))
    environment: str = Field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))

settings = EnvSettings()

app = FastAPI(title="Flood Awareness API")

# Allow Next.js frontend to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.allowed_origins.split(",") if origin.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load models once on startup
system = FloodAwarenessSystem()

from typing import Optional
import math

def _sanitize(obj):
    """Recursively replace nan/inf floats with None for safe JSON serialization."""
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj

class DataRequest(BaseModel):
    lat: float
    lon: float
    date: Optional[str] = None

@app.post("/flood-predictions")
def predict(location: DataRequest):
    try:
        result = system.predictor.predict(location.lat, location.lon, system.df, location.date)
        return _sanitize({
            "predict":          result.predict,
            "station":          result.nearest_station,
            "distance_km":      result.distance_km,
            "risk_tier":        result.flood_risk_tier,
            "risk_icon":        result.risk_icon,
            "probability":      result.flood_probability,
            "tier_probs":       result.tier_probabilities,
            "current_water_level": {
                "label":     result.current_water_level.label,
                "time":      result.current_water_level.time.isoformat(),
                "discharge": result.current_water_level.discharge,
                "level_m":   result.current_water_level.level_m,
                "rise_m":    result.current_water_level.rise_m,
                "alert":     result.current_water_level.alert,
            } if result.current_water_level else None
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
def health():
    return {"status": "ok"}