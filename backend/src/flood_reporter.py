from datetime import datetime

from .channel_converter import ChannelConverter
from .flood_predictor import FloodPredictionResult


class FloodReporter:
    """Concise flood prediction report."""

    def display(self, result: FloodPredictionResult):
        converter = ChannelConverter()
        station   = result.nearest_station
        now_str   = datetime.now().strftime("%d/%m/%Y %H:%M")

        print(f"\n🌊 FLOOD REPORT — {now_str}")
        print(f"📍 {result.user_location['lat']:.4f}, {result.user_location['lon']:.4f} "
              f"(via {station}, {result.distance_km}km away)")
        print(f"{result.risk_icon} {result.flood_risk_tier.upper()} — {result.flood_probability:.0%} probability\n")

        if result.current_water_level:
            print("💧 Current Water Level:")
            entry = result.current_water_level
            time_str = entry.time.strftime("%b %d %H:%M")
            rise_str = f"+{entry.rise_m:.1f}m" if entry.rise_m >= 0 else f"{entry.rise_m:.1f}m"
            icon     = entry.alert["level"].split()[0]
            print(f"  {icon} {time_str} ({entry.label:7s}) — {entry.level_m:.2f}m ASL  {rise_str}  {entry.alert['action']}")

        print()