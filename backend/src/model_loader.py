import os
import joblib

class ModelLoader:
    """Loads all trained models and artifacts from disk."""

    MODEL_FILES = {
        "clf":       "flood_tier_model.pkl",
        "reg":       "flood_probability_model.pkl",
        "le":        "label_encoder.pkl",
        "features":  "feature_list.pkl",
        "threshold": "danger_threshold.pkl",
        "imputer":   "imputer.pkl",
    }

    def __init__(self, model_dir: str = "models"):
        self.model_dir = model_dir

    def load_all(self) -> dict:
        """Load all models and return as a dictionary."""
        print("📦 Loading models...")
        models = {}
        for key, filename in self.MODEL_FILES.items():
            path = os.path.join(self.model_dir, filename)
            if not os.path.exists(path):
                raise FileNotFoundError(f"Model file not found: {path}")
            models[key] = joblib.load(path)
            print(f"   ✅ Loaded {filename}")
        print("✅ All models loaded\n")
        return models