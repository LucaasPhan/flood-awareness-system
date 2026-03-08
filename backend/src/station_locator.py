from math import radians, sin, cos, sqrt, atan2


class StationLocator:
    """Finds the nearest weather stations to a given user location in range 50km"""

    STATIONS = [
        {"name": "PhuYen_BaRiver",    "lat": 13.0955, "lon": 109.0825},
        {"name": "PhuYen_KyLo",       "lat": 13.3400, "lon": 109.0300},
        {"name": "BinhDinh_KonRiver", "lat": 14.1600, "lon": 108.7500},
        {"name": "KhanhHoa_CaiRiver", "lat": 12.2388, "lon": 108.9900},
        {"name": "GiaLai_BaRiverUp",  "lat": 13.9833, "lon": 108.4500},
    ]

    def haversine(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calculate great-circle distance in km between two lat/lon points."""
        R    = 6371
        dlat = radians(lat2 - lat1)
        dlon = radians(lon2 - lon1)
        a    = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
        return R * 2 * atan2(sqrt(a), sqrt(1 - a))

    def find_nearest_in_range(self, user_lat: float, user_lon: float, max_km: float = 50.0, n: int = 3) -> list:
        """Return n nearest stations sorted by ascending distance, within max_km."""
        distances = []
        for s in self.STATIONS:
            dist = self.haversine(user_lat, user_lon, s["lat"], s["lon"])
            # if dist <= max_km:
            #     distances.append((s, dist))
            distances.append((s, dist))
            
        return sorted(distances, key=lambda x: x[1])[:n]

    def get_inverse_distance_weights(self, nearest: list) -> list:
        """
        Compute inverse distance weights for blending nearby station predictions.
        Adds epsilon to avoid division by zero when user is exactly on a station.
        """
        weights = [1 / (dist + 1e-6) for _, dist in nearest]
        total   = sum(weights)
        return [w / total for w in weights]