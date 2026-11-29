import os

import joblib
import numpy as np
import pandas as pd
from fastapi import HTTPException

# load all models once at startup
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.path.join(BASE, "models")

iso_forest = joblib.load(os.path.join(MODELS, "isolation_forest.pkl"))
xgb_model = joblib.load(os.path.join(MODELS, "xgb_model.pkl"))
scaler = joblib.load(os.path.join(MODELS, "scaler.pkl"))
le = joblib.load(os.path.join(MODELS, "label_encoder.pkl"))
explainer = joblib.load(os.path.join(MODELS, "shap_explainer.pkl"))

ATTACK_CLASSES = list(le.classes_)
FEATURES = list(scaler.feature_names_in_)
NORMAL = "Normal Traffic"
CONFIDENCE_THRESHOLD = 0.7


def prepare(features: dict) -> pd.DataFrame:
    """Validate a flow and return it in the training column order."""
    missing = [f for f in FEATURES if f not in features]
    unknown = [f for f in features if f not in FEATURES]
    if missing or unknown:
        raise HTTPException(422, f"missing features: {missing}; unknown features: {unknown}")
    try:
        values = [float(features[f]) for f in FEATURES]
    except (TypeError, ValueError):
        raise HTTPException(422, "all features must be numeric")
    if not np.isfinite(values).all():
        raise HTTPException(422, "features must not be NaN or infinite")
    return pd.DataFrame([values], columns=FEATURES)


def run_detection(features: dict) -> dict:
    raw = prepare(features)
    scaled = scaler.transform(raw)

    # XGBoost classifies every flow
    proba = xgb_model.predict_proba(scaled)[0]
    class_idx = int(np.argmax(proba))
    confidence = float(proba[class_idx])
    predicted_class = ATTACK_CLASSES[class_idx]

    result = {
        "tier_reached": 1,
        "flagged": False,
        # recorded for later analysis only, it never blocks or raises an alert
        "anomaly_score": float(iso_forest.decision_function(scaled)[0]),
        "attack_type": "benign",
        "confidence_score": confidence,
        "top_shap_features": None,
    }

    if predicted_class == NORMAL:
        return result

    result.update(tier_reached=2, flagged=True, attack_type=predicted_class)
    if confidence < CONFIDENCE_THRESHOLD:
        return result

    # explain confident attack predictions, shape is (1, n_features, n_classes)
    sv = explainer(scaled).values[0, :, class_idx]
    top = np.argsort(np.abs(sv))[::-1][:5]
    result["tier_reached"] = 3
    result["top_shap_features"] = {
        FEATURES[i]: {"value": float(raw.iat[0, i]), "shap": float(sv[i])} for i in top
    }
    return result
