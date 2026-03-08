from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from .channel_converter import ChannelConverter
from .station_locator import StationLocator
from .live_data_fetcher import LiveDataFetcher

@dataclass
class WaterLevelEntry:
    label:         str
    time:          datetime
    discharge:     float
    level_m:       float   # predicted water level (m ASL)
    rise_m:        float   # rise above normal level (m)
    alert:         dict


@dataclass
class FloodPredictionResult:
    predict:              bool
    user_location:        dict
    nearest_station:      str
    distance_km:          float
    flood_risk_tier:      str
    risk_icon:            str
    flood_probability:    float
    tier_probabilities:   dict
    current_water_level:  WaterLevelEntry | None


class FloodPredictor:
    """
    Core prediction engine.
    Combines classification, regression, and forecast models
    to produce a full flood risk assessment for a user location.
    """

    TIER_ICONS = {
        "Safe":    "🟢",
        "Watch":   "🟡",
        "Warning": "🟠",
        "Danger":  "🔴",
    }

    def __init__(self, models: dict):
        self.clf       = models["clf"]
        self.reg       = models["reg"]
        self.le        = models["le"]
        self.features  = models["features"]
        self.threshold = models["threshold"]
        self.imputer   = models["imputer"]
        classes = list(self.le.classes_)
        self.danger_idx = classes.index("Danger")
        self.warning_idx = classes.index("Warning")
        self.watch_idx = classes.index("Watch")
        self.locator    = StationLocator()
        self.converter  = ChannelConverter()
        self.live_fetcher = LiveDataFetcher()

    def _get_latest_features(self, station_name: str, df: pd.DataFrame, date: str = None) -> pd.Series:
        def robust_sign_log(x):
            if pd.isna(x):
                return float('nan')
            return np.sign(x) * np.log1p(np.abs(x))

        try:
            row = self.live_fetcher.fetch(station_name, date)
        except Exception as e:
            print(f"   ⚠️ Live fetch failed for {station_name}: {e}")
            print(f"   ↩️  Falling back to latest historical data")
            
            # Use O(1) indexed lookup instead of iterative O(n) scan
            row = df.loc[station_name].copy()
            
        # Reconstruct any dynamically generated features not present in the historical CSV or live fetch output
        if "capacity_ratio" not in row:
            danger_q = self.live_fetcher.DANGER_THRESHOLDS.get(station_name, 1000.0)
            row["capacity_ratio"] = row.get("river_discharge_m3s", 0) / danger_q
            
        if "discharge_change_1d_log" not in row:
            row["discharge_change_1d_log"] = robust_sign_log(row.get("discharge_change_1d", float('nan')))
        if "river_discharge_m3s_log" not in row:
            row["river_discharge_m3s_log"] = np.log1p(row.get("river_discharge_m3s", 0))
        if "precip_3day_log" not in row:
            row["precip_3day_log"] = np.log1p(row.get("precip_3day", 0))
            
        return row

    def _weighted_inference(self, nearest: list, weights: list, df: pd.DataFrame, date: str = None) -> dict:
        """
        Run inference for each nearby station and blend results
        using inverse distance weighting.
        """
        # 1. Ensure weights sum to 1.0 (Normalization)
        total_w = sum(weights)
        if total_w == 0:
            return {"severity": 0, "proba": np.zeros(len(self.le.classes_)), "discharge": 0}
        
        norm_weights = [w / total_w for w in weights]

        weighted_severity  = 0.0
        weighted_proba     = np.zeros(len(self.le.classes_))
        current_discharge  = 0.0

        for (station, _), weight in zip(nearest, norm_weights):
            # Fetch features for this specific station, forwarding the requested date
            features = self._get_latest_features(station["name"], df, date=date)
            
            # Convert Series to DataFrame for the model
            X_input = pd.DataFrame([features])[self.features]

            # Impute NaNs before predicting
            if self.imputer:
                X_input = self.imputer.transform(X_input)

            # Accumulate Classification and Regression
            weighted_severity += float(self.reg.predict(X_input).clip(0, 1)[0]) * weight
            weighted_proba    += self.clf.predict_proba(X_input)[0] * weight
            current_discharge += float(features["river_discharge_m3s"]) * weight

        return {
            "severity":  weighted_severity,
            "proba":     weighted_proba,
            "discharge": current_discharge,
        }

    def _apply_threshold(self, proba: np.ndarray) -> str:
        """Apply danger threshold and return risk tier label."""
        WARNING_CONFIDENCE_THRESHOLD = 0.55  # Require at least 55% confidence to trigger a Warning
        
        # 1. Check for ML Danger (Highest Priority)
        if proba[self.danger_idx] >= self.threshold:
            final_pred_idx = self.danger_idx
            
        else:
            raw_pred_idx = int(np.argmax(proba))
            
            # 2. Check for Weak Warnings (Downgrade to Watch)
            if raw_pred_idx == self.warning_idx and proba[self.warning_idx] < WARNING_CONFIDENCE_THRESHOLD:
                final_pred_idx = self.watch_idx
                
            # 3. Standard ML Prediction
            else:
                final_pred_idx = raw_pred_idx
                
        return self.le.inverse_transform([final_pred_idx])[0]

    def _discharge_to_level(self, discharge: float, station_name: str) -> float:
        """
        Approximate water level (m ASL) using a Power-Law Rating Curve.
        Q = C * (H - H0)^n -> H = H_0 + (Q/C)^(1/n)
        """
        normal_h = self.converter.get_normal_level(station_name)
        danger_h = self.converter.get_danger_level(station_name)
        peak_h   = self.converter.get_peak_level(station_name)

        # Get the discharge volume that typically triggers a 'Danger' level at this station
        # If your converter doesn't have this, you'll need a fallback/default per station
        danger_q = self.converter.get_danger_discharge(station_name) 
        
        if discharge <= 0:
            return float(normal_h)

        # Hydrological Power Law: level rise is proportional to the root of discharge
        # Using 2.0 (square root) as a standard natural channel exponent approximation
        exponent = 2.0 
        scale = (danger_h - normal_h) / (danger_q ** (1/exponent))
        
        level = normal_h + scale * (discharge ** (1/exponent))
        
        # Clamp between a bit below normal and the historic peak
        return round(float(np.clip(level, normal_h - 0.5, peak_h)), 2)

    def _get_current_water_level(
        self, discharge_now: float, station_name: str, date: str = None
    ) -> WaterLevelEntry:
        now = datetime.now()
        if date:
            now = datetime.strptime(date, "%Y-%m-%d")

        # Guard against NaN discharge (e.g. when live fetch fails)
        if discharge_now is None or (isinstance(discharge_now, float) and np.isnan(discharge_now)):
            discharge_now = 0.0

        level_m = self._discharge_to_level(discharge_now, station_name)
        rise_m  = self.converter.get_rise_above_normal(level_m, station_name)
        alert   = self.converter.get_flood_action(level_m, station_name)
        
        return WaterLevelEntry(
            label="Now",
            time=now,
            discharge=round(float(discharge_now), 2),
            level_m=level_m,
            rise_m=rise_m,
            alert=alert,
        )

    def predict(self, user_lat: float, user_lon: float, df: pd.DataFrame = None, date: str = None) -> FloodPredictionResult:
        # 1. Locate and Weight Stations
        nearest = self.locator.find_nearest_in_range(user_lat, user_lon, n=3)
        if not nearest:
            return self._empty_result(user_lat, user_lon)
        
        weights = self.locator.get_inverse_distance_weights(nearest)

        # 2. Run Weighted Inference (ML Logic) — pass date so stations fetch the right day
        inf = self._weighted_inference(nearest, weights, df, date=date)
        
        # 3. Determine ML Risk Tier
        ml_risk_tier = self._apply_threshold(inf["proba"])

        # 4. Generate Current Water Level (Physical Logic)
        primary_station = nearest[0][0]["name"]
        current_water_level = self._get_current_water_level(
            inf["discharge"], primary_station, date
        )

        # ==========================================================
        # PHYSICAL TRUTH OVERRIDE — higher severity wins
        # ==========================================================
        physical_tier = current_water_level.alert["level"].split(" ")[-1].capitalize()
        severity_map  = {"Safe": 0, "Watch": 1, "Warning": 2, "Danger": 3}
        final_risk_tier = ml_risk_tier
        if severity_map.get(physical_tier, 0) > severity_map.get(ml_risk_tier, 0):
            print(f"⚠️ Physical Override triggered for {primary_station}: "
                  f"ML said {ml_risk_tier}, Physical Level says {physical_tier}")
            final_risk_tier = physical_tier
        # ==========================================================

        # Sync current_water_level.alert with the final tier so the
        # recommended action always matches what is displayed.
        current_water_level.alert = self.converter.get_alert_for_tier(final_risk_tier)

        return FloodPredictionResult(
            predict=True,
            user_location={"lat": user_lat, "lon": user_lon},
            nearest_station=primary_station,
            distance_km=round(nearest[0][1], 1),
            flood_risk_tier=final_risk_tier,
            risk_icon=self.TIER_ICONS.get(final_risk_tier, "⚪"),
            flood_probability=round(np.clip(inf["severity"], 0, 1), 3),
            tier_probabilities={
                cls: round(float(inf["proba"][i]), 3)
                for i, cls in enumerate(self.le.classes_)
            },
            current_water_level=current_water_level
        )

    def _empty_result(self, lat, lon):
        return FloodPredictionResult(
            False, {"lat": lat, "lon": lon}, "", 0.0, "", "", 0.0, {}, None
        )