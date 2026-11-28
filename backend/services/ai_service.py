from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class RiskPrediction:
    score: float
    explanation: str


class AIService:
    def __init__(self) -> None:
        self.model_path = os.getenv("XGBOOST_MODEL_PATH")

    def predict_risk(self, features: dict[str, float]) -> RiskPrediction:
        score = min(max(sum(features.values()) / max(len(features), 1), 0.0), 1.0)
        if self.model_path:
            explanation = f"Model path configured at {self.model_path}; using fallback heuristic score."
        else:
            explanation = "No trained model configured; using a deterministic heuristic score."
        return RiskPrediction(score=round(score, 3), explanation=explanation)
