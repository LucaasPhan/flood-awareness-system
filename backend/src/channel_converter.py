from dataclasses import dataclass

@dataclass
class ChannelParams:
    normal_m:   float  # mean normal water level (m above sea level) — MARD data
    watch_m:    float  # Báo động I   — official MARD alarm level
    warning_m:  float  # Báo động II  — official MARD alarm level
    danger_m:   float  # Báo động III — official MARD alarm level
    peak_m:     float  # historical peak water level
    danger_q:   float  # discharge volume that typically triggers a 'Danger' level at this station


class ChannelConverter:
    """
    Converts predicted water level to flood alert status.
    All levels are in meters above sea level (m ASL) from MARD official data.

    Safe    : below Báo động I
    Watch   : at or above Báo động I
    Warning : at or above Báo động II
    Danger  : at or above Báo động III
    """

    CHANNEL_PARAMS = {
        # Source: MARD official flood alarm levels + mean normal levels
        "PhuYen_BaRiver": ChannelParams(
            normal_m  = 31.20,   # Củng Sơn, Ba River
            watch_m   = 37.00,   # Báo động I
            warning_m = 38.50,   # Báo động II
            danger_m  = 34.50,   # Báo động III
            peak_m    = 40.99,   # historical peak 2025
            danger_q  = 1500.00,# Báo động III trigger river dischange (m3/s)
        ),
        "PhuYen_KyLo": ChannelParams(
            normal_m  =  3.15,   # Hà Bằng, Kỳ Lộ River
            watch_m   =  7.50,
            warning_m =  8.50,
            danger_m  =  9.50,
            peak_m    = 10.20,
            danger_q  = 800.00,
        ),
        "BinhDinh_KonRiver": ChannelParams(
            normal_m  =  2.80,   # Thạnh Hòa, Kôn River
            watch_m   =  6.00,
            warning_m =  7.00,
            danger_m  =  8.00,
            peak_m    =  9.46,
            danger_q  = 1200.00,
        ),
        "KhanhHoa_CaiRiver": ChannelParams(
            normal_m  =  3.95,   # Đồng Trăng, Cái River
            watch_m   =  8.00,
            warning_m =  9.00,
            danger_m  = 11.00,
            peak_m    = 13.14,
            danger_q  = 1800.00,
        ),
        "GiaLai_BaRiverUp": ChannelParams(
            normal_m  = 402.50,  # An Khê, Upper Ba River
            watch_m   = 404.50,
            warning_m = 405.50,
            danger_m  = 406.50,
            peak_m    = 406.27,
            danger_q  = 500.00,
        ),
    }

    def _get_params(self, station_name: str) -> ChannelParams:
        """Safe lookup for station parameters with a fallback."""
        if station_name not in self.CHANNEL_PARAMS:
            # Fallback to a generic profile or raise a specific error
            raise ValueError(f"Station {station_name} not found in MARD configuration.")
        return self.CHANNEL_PARAMS[station_name]

    def get_danger_discharge(self, station_name: str) -> float:
        """Return the discharge volume that typically triggers a 'Danger' level at this station."""
        return self._get_params(station_name).danger_q

    def get_rise_above_normal(self, current_level_m: float, station_name: str) -> float:
        """Return how many meters the water has risen above mean normal level."""
        params = self._get_params(station_name)
        return round(current_level_m - params.normal_m, 2)

    def get_flood_action(self, current_level_m: float, station_name: str) -> dict:
        """
        Return alert level and action based on current water level (m ASL)
        compared against official MARD alarm thresholds.
        """
        params = self.CHANNEL_PARAMS[station_name]

        if current_level_m >= params.danger_m:
            return {
                "level":  "🔴 DANGER",
                "action": "Immediate evacuation needed",
                "color":  "red",
            }
        elif current_level_m >= params.warning_m:
            return {
                "level":  "🟠 WARNING",
                "action": "Prepare to evacuate, move valuables to higher ground",
                "color":  "orange",
            }
        elif current_level_m >= params.watch_m:
            return {
                "level":  "🟡 WATCH",
                "action": "Monitor situation closely, avoid river areas",
                "color":  "yellow",
            }
        else:
            return {
                "level":  "🟢 SAFE",
                "action": "No immediate action needed",
                "color":  "green",
            }

    def get_normal_level(self, station_name: str) -> float:
        """Return mean normal water level (m ASL) for a station."""
        return self.CHANNEL_PARAMS[station_name].normal_m

    def get_danger_level(self, station_name: str) -> float:
        """Return Báo động III danger level (m ASL) for a station."""
        return self.CHANNEL_PARAMS[station_name].danger_m

    def get_peak_level(self, station_name: str) -> float:
        """Return historical peak water level (m ASL) for a station."""
        return self.CHANNEL_PARAMS[station_name].peak_m

    # Canonical alert dicts keyed by tier name
    _TIER_ALERTS = {
        "Danger":  {"level": "🔴 DANGER",  "action": "Immediate evacuation needed",                         "color": "red"},
        "Warning": {"level": "🟠 WARNING", "action": "Prepare to evacuate, move valuables to higher ground", "color": "orange"},
        "Watch":   {"level": "🟡 WATCH",   "action": "Monitor situation closely, avoid river areas",         "color": "yellow"},
        "Safe":    {"level": "🟢 SAFE",    "action": "No immediate action needed",                           "color": "green"},
    }

    def get_alert_for_tier(self, tier: str) -> dict:
        """Return the canonical alert dict for a named risk tier.
        
        Used to sync current_water_level.alert with the final_risk_tier so
        the recommended action always matches what is displayed to the user.
        """
        return self._TIER_ALERTS.get(tier, self._TIER_ALERTS["Safe"])