import pandas as pd

from .model_loader import ModelLoader
from .flood_predictor import FloodPredictor, FloodPredictionResult
from .flood_reporter import FloodReporter


class FloodAwarenessSystem:
    """
    Top-level orchestrator — single entry point for the flood prediction pipeline.

    Usage:
        system = FloodAwarenessSystem()
        result = system.run(user_lat=13.0955, user_lon=109.0825)
    """

    def __init__(
        self,
        model_dir: str = "models",
        data_path: str = "data/processed/FINAL_DATASET.csv",
    ):
        loader         = ModelLoader(model_dir)
        models         = loader.load_all()
        df             = pd.read_csv(data_path)
        df["date"]     = pd.to_datetime(df["date"])
        
        # Optimization: Pre-compute the latest historical row per station
        # This replaces the old iterative filtering with an indexed lookup (O(1))
        self.df = df.sort_values("date").groupby("station").tail(1).set_index("station")
        
        self.predictor = FloodPredictor(models)
        self.reporter  = FloodReporter()
        print("✅ Flood Awareness System ready\n")

    def run(self, user_lat: float, user_lon: float, date: str = None) -> FloodPredictionResult:
        """
        Run the full prediction pipeline for a user location.

        Args:
            user_lat: User's latitude
            user_lon: User's longitude
            date: Date for prediction (optional)

        Returns:
            FloodPredictionResult with risk tier, probability, and current water level
        """
        result = self.predictor.predict(user_lat, user_lon, self.df, date)
        self.reporter.display(result)
        return result