# src/live_data_fetcher.py

import openmeteo_requests
import requests
import requests_cache
import pandas as pd
import numpy as np
from datetime import datetime, timedelta


class LiveDataFetcher:
    """
    Fetches real-time hydrological and hydrometeorological data
    for a given station using the same sources as training data.
    """

    # Must match exactly what was used during training
    STATIC_FEATURES = {
        "PhuYen_BaRiver": {
            "elevation_m": 129.0, "slope_deg": 18.360678, "twi": 2.712379,
            "flow_accumulation": 15.065067, "river_proximity": 2.776647,
            "low_elevation_flag": 0, "high_twi_flag": 0,
            "lat": 13.0955, "lon": 109.0825,
        },
        "PhuYen_KyLo": {
            "elevation_m": 199.0, "slope_deg": 20.773860, "twi": 2.712379,
            "flow_accumulation": 15.065067, "river_proximity": 2.776647,
            "low_elevation_flag": 0, "high_twi_flag": 0,
            "lat": 13.3400, "lon": 109.0300,
        },
        "BinhDinh_KonRiver": {
            "elevation_m": 245.0, "slope_deg": 25.809582, "twi": 2.712379,
            "flow_accumulation": 15.065067, "river_proximity": 2.776647,
            "low_elevation_flag": 0, "high_twi_flag": 0,
            "lat": 14.1600, "lon": 108.7500,
        },
        "KhanhHoa_CaiRiver": {
            "elevation_m": 32.0, "slope_deg": 0.979284, "twi": 2.712379,
            "flow_accumulation": 15.065067, "river_proximity": 2.776647,
            "low_elevation_flag": 0, "high_twi_flag": 0,
            "lat": 12.2388, "lon": 108.9900,
        },
        "GiaLai_BaRiverUp": {
            "elevation_m": 473.0, "slope_deg": 2.495358, "twi": 2.712379,
            "flow_accumulation": 15.065067, "river_proximity": 2.776647,
            "low_elevation_flag": 0, "high_twi_flag": 0,
            "lat": 13.9833, "lon": 108.4500,
        },
    }

    DANGER_THRESHOLDS = {
        "PhuYen_BaRiver": 1500,
        "PhuYen_KyLo":    800,
        "BinhDinh_KonRiver": 1200,
        "KhanhHoa_CaiRiver": 1800,
        "GiaLai_BaRiverUp": 500,
    }

    def __init__(self):
        cache_session  = requests_cache.CachedSession('.cache', expire_after=3600)
        self.openmeteo = openmeteo_requests.Client(session=cache_session)

    def _resolve_target_date(self, lat: float, lon: float, requested_date: str = None) -> datetime:
        """
        Determine the actual date to fetch data for. Will automatically step back days 
        if the API doesn't have data yet (e.g. before data drops or timezone diffs).
        """
        if requested_date:
            return datetime.strptime(requested_date, "%Y-%m-%d")
            
        now = datetime.now()
        target = now
        if target.hour < 1:
            target -= timedelta(days=1)
            
        # Dynamically ensure we don't exceed the API's max date
        for _ in range(5):
            date_str = target.strftime("%Y-%m-%d")
            params = {
                "latitude": lat,
                "longitude": lon,
                "daily": "precipitation_sum",
                "start_date": date_str,
                "end_date": date_str,
                "timezone": "Asia/Bangkok",
            }
            try:
                r = requests.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=10)
                if r.status_code == 200:
                    return target
                elif r.status_code == 400:
                    data = r.json()
                    if "out of allowed range" in data.get("reason", ""):
                        target -= timedelta(days=1)
                        continue
            except Exception:
                pass
            break
            
        return target

    def _fetch_discharge(self, lat: float, lon: float, target_date: datetime) -> dict:
        """Fetch target day's river discharge from Open-Meteo Flood API."""
        today  = target_date.strftime("%Y-%m-%d")
        params = {
            "latitude":   lat,
            "longitude":  lon,
            "daily":      "river_discharge_max",
            "start_date": today,
            "end_date":   today,
        }
        try:
            # Use a direct request (no caching) to guarantee fresh data
            raw = requests.get(
                "https://flood-api.open-meteo.com/v1/flood",
                params=params,
                timeout=10,
            )
            raw.raise_for_status()
            data = raw.json()
            # The API returns a list under "river_discharge_max"
            peak_q = float(data["daily"]["river_discharge_max"][0])
            print(f"   🔍 Discharge: {peak_q}")
            return {"river_discharge_m3s": peak_q}
        except Exception as e:
            # Attempt to log the raw response for diagnosis
            try:
                raw = requests.get(
                    "https://flood-api.open-meteo.com/v1/flood",
                    params=params,
                    timeout=10,
                )
                print(f"   🔍 Discharge API raw status: {raw.status_code}, "
                      f"content length: {len(raw.content)} bytes")
                if raw.status_code != 200:
                    print(f"   🔍 Discharge API error body: {raw.text[:300]}")
            except Exception as http_e:
                print(f"   🔍 Could not fetch raw discharge response: {http_e}")
            print(f"   ⚠️ _fetch_discharge failed ({e}); returning NaN fallback")
            return {"river_discharge_m3s": float("nan")}

    def _fetch_weather(self, lat: float, lon: float, target_date: datetime) -> dict:
        """Fetch target day's weather from Open-Meteo Archive API."""
        today  = target_date.strftime("%Y-%m-%d")
        params = {
            "latitude":  lat,
            "longitude": lon,
            "daily": [
                "precipitation_sum",
                "rain_sum",
                "et0_fao_evapotranspiration",
            ],
            "start_date": today,
            "end_date":   today,
            "timezone":   "Asia/Bangkok",
        }
        try:
            r     = self.openmeteo.weather_api("https://archive-api.open-meteo.com/v1/archive", params=params)
            daily = r[0].Daily()
            return {
                "precipitation_mm":      float(daily.Variables(0).ValuesAsNumpy()[0]),
                "rain_mm":               float(daily.Variables(1).ValuesAsNumpy()[0]),
                "evapotranspiration_mm": float(daily.Variables(2).ValuesAsNumpy()[0]), # 2 because there are 3 variables requested, originally it was 6
            }
        except Exception as e:
            try:
                raw = requests.get(
                    "https://archive-api.open-meteo.com/v1/archive",
                    params=params, timeout=10
                )
                print(f"   🔍 Weather API raw status: {raw.status_code}, "
                      f"content length: {len(raw.content)} bytes")
                if raw.status_code != 200:
                    print(f"   🔍 Weather API error body: {raw.text[:300]}")
            except Exception as http_e:
                print(f"   🔍 Could not fetch raw weather response: {http_e}")
            print(f"   ⚠️ _fetch_weather failed ({e}); returning NaN fallback")
            return {
                "precipitation_mm":      float("nan"),
                "rain_mm":               float("nan"),
                "evapotranspiration_mm": float("nan"),
            }

    def _fetch_soil(self, lat: float, lon: float, target_date: datetime) -> dict:
        """Fetch target day's soil moisture from NASA POWER API."""
        try:
            today = target_date.strftime("%Y%m%d")
            url   = "https://power.larc.nasa.gov/api/temporal/daily/point"
            params = {
                "parameters": "GWETTOP,GWETROOT,GWETPROF",
                "community":  "AG",
                "longitude":  lon,
                "latitude":   lat,
                "start":      today,
                "end":        today,
                "format":     "JSON",
            }
            r    = requests.get(url, params=params, timeout=30)
            r.raise_for_status()
            data = r.json()["properties"]["parameter"]

            date_key = list(data["GWETTOP"].keys())[0]
            top  = data["GWETTOP"][date_key]
            root = data["GWETROOT"][date_key]
            prof = data["GWETPROF"][date_key]

            saturation = None
            if all(v is not None for v in [top, root, prof]):
                saturation = round(top * 0.5 + root * 0.3 + prof * 0.2, 4)

            return {
                "soil_saturation_index":  saturation,
            }
        except Exception as e:
            print(f"   ⚠️ _fetch_soil failed ({e}); returning NaN fallback")
            return {
                "soil_saturation_index":  None, # Imputer will handle this
            }

    def _fetch_recent_history(self, lat: float, lon: float, target_date: datetime, days: int = 14) -> pd.DataFrame:
        """
        Fetch past N days of discharge + weather to compute
        rolling features (precip_3day, precip_7day, discharge_7day_avg etc.)
        These must match the features used during training.
        Returns an empty DataFrame on failure so rolling features degrade gracefully.
        """
        end   = target_date
        start = end - timedelta(days=days)
        date_index = pd.date_range(
            start=start.date(), periods=days + 1, freq="D"
        )

        # --- Discharge history ---
        params = {
            "latitude":   lat,
            "longitude":  lon,
            "daily":      "river_discharge",
            "start_date": start.strftime("%Y-%m-%d"),
            "end_date":   end.strftime("%Y-%m-%d"),
        }
        try:
            r     = self.openmeteo.weather_api("https://flood-api.open-meteo.com/v1/flood", params=params)[0]
            daily = r.Daily()
            dates = pd.date_range(
                start=pd.to_datetime(daily.Time(), unit="s", utc=True),
                end=pd.to_datetime(daily.TimeEnd(), unit="s", utc=True),
                freq=pd.Timedelta(seconds=daily.Interval()),
                inclusive="left"
            )
            df = pd.DataFrame({
                "date":                pd.to_datetime(dates).tz_localize(None),
                "river_discharge_m3s": daily.Variables(0).ValuesAsNumpy(),
            })
        except Exception as e:
            print(f"   ⚠️ History discharge fetch failed ({e}); using NaN history")
            df = pd.DataFrame({
                "date":                pd.to_datetime(date_index),
                "river_discharge_m3s": [float("nan")] * len(date_index),
            })

        # --- Weather history ---
        w_params = {
            "latitude":   lat,
            "longitude":  lon,
            "daily":      ["precipitation_sum", "et0_fao_evapotranspiration"],
            "start_date": start.strftime("%Y-%m-%d"),
            "end_date":   end.strftime("%Y-%m-%d"),
            "timezone":   "Asia/Bangkok",
        }
        try:
            r2     = self.openmeteo.weather_api("https://archive-api.open-meteo.com/v1/archive", params=w_params)[0]
            daily2 = r2.Daily()
            df["precipitation_mm"]      = daily2.Variables(0).ValuesAsNumpy()
            df["evapotranspiration_mm"] = daily2.Variables(1).ValuesAsNumpy()
        except Exception as e:
            print(f"   ⚠️ History weather fetch failed ({e}); using NaN history")
            df["precipitation_mm"]      = float("nan")
            df["evapotranspiration_mm"] = float("nan")

        return df

    def _compute_rolling_features(self, history: pd.DataFrame, today: dict, target_date: datetime) -> dict:
        """Compute rolling window features from recent history + today."""
        df = history.copy()

        # Append today as last row for rolling calculation
        today_row = pd.DataFrame([{
            "date":                pd.Timestamp(target_date.date()),
            "river_discharge_m3s": today["river_discharge_m3s"],
            "precipitation_mm":    today["precipitation_mm"],
            "evapotranspiration_mm": today["evapotranspiration_mm"],
        }])
        df = pd.concat([df, today_row], ignore_index=True).sort_values("date")

        precip_3day  = df["precipitation_mm"].rolling(3).sum().iloc[-1]
        d_change_1d  = df["river_discharge_m3s"].diff(1).iloc[-1]

        return {
            "precip_3day":         precip_3day,
            "discharge_change_1d": d_change_1d,
        }

    def fetch(self, station_name: str, date: str = None) -> pd.Series:
        """
        Fetch all live features for a station and return as a Series
        ready to feed into the model. Matches training feature names exactly.
        """
        static = self.STATIC_FEATURES[station_name]
        lat, lon = static["lat"], static["lon"]

        print(f"   📡 Fetching live data for {station_name}...")

        target_date = self._resolve_target_date(lat, lon, date)

        discharge = self._fetch_discharge(lat, lon, target_date)
        weather   = self._fetch_weather(lat, lon, target_date)
        soil      = self._fetch_soil(lat, lon, target_date)
        history   = self._fetch_recent_history(lat, lon, target_date)
        rolling   = self._compute_rolling_features(history, {**discharge, **weather}, target_date)

        danger_q = self.DANGER_THRESHOLDS.get(station_name, 1000.0) # 1000 as safe fallback
        capacity_ratio = discharge["river_discharge_m3s"] / danger_q

        # Combine all features
        features = {
            **discharge,
            **weather,
            **soil,
            **rolling,
            **static,
            "capacity_ratio": capacity_ratio,
            "effective_rainfall":    weather["precipitation_mm"] - weather["evapotranspiration_mm"],
            "saturated_soil_x_rain": (soil["soil_saturation_index"] or 0) * rolling["precip_3day"],
        }

        return pd.Series(features)