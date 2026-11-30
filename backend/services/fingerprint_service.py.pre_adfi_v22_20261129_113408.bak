import json
import os
import re
from typing import Any, Dict, Tuple

import joblib
import pandas as pd

MODEL_V1_PATH = os.path.join(os.path.dirname(__file__), "..", "ml", "models", "fingerprint_model.joblib")
MODEL_V2_PATH = os.path.join(os.path.dirname(__file__), "..", "ml", "models", "adfi_v2_model.joblib")
MODEL_VERSION = "ASVRF-RF-v1.0"

_model_v1 = None
_model_v2_bundle = None


def load_v2_bundle():
    """Loads calibrated ADFI v2 bundle if trained and available."""
    global _model_v2_bundle
    if _model_v2_bundle is not None:
        return _model_v2_bundle
    if os.path.exists(MODEL_V2_PATH):
        try:
            _model_v2_bundle = joblib.load(MODEL_V2_PATH)
            return _model_v2_bundle
        except Exception as e:
            print(f"Warning: Failed to load ADFI v2 bundle from '{MODEL_V2_PATH}': {e}")
    return None


def load_model():
    """Loads trained Joblib Random Forest v1 pipeline safely."""
    global _model_v1
    if _model_v1 is not None:
        return _model_v1

    if os.path.exists(MODEL_V1_PATH):
        try:
            _model_v1 = joblib.load(MODEL_V1_PATH)
            return _model_v1
        except Exception as e:
            print(f"Warning: Failed to load ML model from '{MODEL_V1_PATH}': {e}")
            return None
    return None


def parse_capacity_to_gb(capacity_str: str) -> float:
    """Parses capacity strings like '1.0 TB' or '500 GB' into numeric gigabytes."""
    if not capacity_str or capacity_str.lower() == "unknown":
        return 0.0

    match = re.search(r"([\d\.]+)\s*([A-Za-z]+)", capacity_str)
    if not match:
        return 0.0

    val = float(match.group(1))
    unit = match.group(2).upper()

    if "TB" in unit:
        return val * 1024.0
    if "GB" in unit:
        return val
    if "MB" in unit:
        return val / 1024.0
    if "PB" in unit:
        return val * 1024.0 * 1024.0
    return val


def heuristic_fallback_predict(features: Dict[str, Any]) -> Tuple[str, float, str | None]:
    """Rule-based fallback when ML model file is not available."""
    dev_type = (features.get("device_type") or "").lower()
    interface = (features.get("interface") or "").lower()
    name = (features.get("name") or "").lower()
    model = (features.get("model") or "").lower()

    warning = "ML model file unavailable. Classification generated using rule-based fallback."

    if "nvme" in interface or "nvme" in dev_type or "nvme" in name or "nvme" in model:
        return "NVMe Solid-State Storage", 0.85, warning
    if "usb" in interface or "usb" in dev_type:
        return "USB Removable Flash Storage", 0.82, warning
    if "hdd" in dev_type or features.get("rota") == 1:
        return "Mechanical Hard Disk Drive", 0.80, warning
    if "ssd" in dev_type or "sata" in interface:
        return "SATA Solid-State Drive", 0.80, warning
    return "Legacy / Unknown Storage Device", 0.50, f"{warning} Input characteristics are underspecified."


def _compute_completeness(device_dict: Dict[str, Any]) -> float:
    if device_dict.get("metadata_completeness") is not None:
        return float(device_dict["metadata_completeness"])
    keys = ["model", "manufacturer", "device_type", "capacity", "interface", "filesystem", "health_info"]
    known = sum(1 for k in keys if str(device_dict.get(k) or "").strip().lower() not in {"", "unknown", "n/a", "none"})
    return round(known / len(keys), 3)


def predict_device_fingerprint(device_dict: Dict[str, Any], prefer_v2: bool = True) -> Dict[str, Any]:
    """
    Predicts device category using ADFI v2 calibrated ensemble (if available) or v1 Random Forest.
    Computes recognition status, calibrated confidence, metadata completeness, and real feature importances.
    """
    capacity_gb = parse_capacity_to_gb(device_dict.get("capacity", ""))
    interface = device_dict.get("interface", "unknown")
    device_type = device_dict.get("device_type", "unknown")
    filesystem = device_dict.get("filesystem", "unknown")
    read_only = 1 if device_dict.get("read_only") else 0
    vendor = device_dict.get("manufacturer") or device_dict.get("model") or "Unknown"
    health = device_dict.get("health_info", "Unknown")
    completeness = _compute_completeness(device_dict)

    # Parse raw_metadata for extra ADFI v2 attributes if present
    raw_meta = {}
    if isinstance(device_dict.get("raw_metadata"), str):
        try:
            raw_meta = json.loads(device_dict["raw_metadata"])
        except Exception:
            raw_meta = {}
    elif isinstance(device_dict.get("raw_metadata"), dict):
        raw_meta = device_dict["raw_metadata"]

    if "hdd" in device_type.lower():
        rota = 1
    elif device_type.lower() == "unknown":
        rota = -1
    else:
        rota = 0

    power_on_hours = int(raw_meta.get("power_on_hours", 0) or 0)
    wear_level_pct = int(raw_meta.get("wear_level_pct", 0) or 0)
    smart_supported = 0 if (health == "Unknown" or "usb" in interface.lower()) else 1
    removable_flag = 1 if ("usb" in interface.lower() or "usb" in device_type.lower()) else 0

    v2_bundle = load_v2_bundle() if prefer_v2 else None
    probabilities_map: Dict[str, float] = {}
    calibrated = False
    feature_importance: Dict[str, float] = {
        "device_type": 0.35,
        "interface": 0.30,
        "capacity_gb": 0.20,
        "filesystem": 0.10,
        "vendor": 0.05,
    }

    if v2_bundle is not None:
        try:
            input_df = pd.DataFrame([{
                "interface": interface,
                "device_type": device_type,
                "filesystem": filesystem,
                "manufacturer_vendor": vendor,
                "health_status": health,
                "capacity_gb": capacity_gb,
                "read_only": read_only,
                "rota": rota,
                "power_on_hours": power_on_hours,
                "wear_level_pct": wear_level_pct,
                "smart_supported": smart_supported,
                "removable_flag": removable_flag,
            }])
            probs = v2_bundle["pipeline"].predict_proba(input_df)[0]
            classes = v2_bundle["label_encoder_classes"]
            max_idx = int(probs.argmax())
            predicted_cat = str(classes[max_idx])
            confidence = round(float(probs[max_idx]), 4)
            probabilities_map = {str(c): round(float(p), 4) for c, p in zip(classes, probs)}
            feature_importance = v2_bundle.get("feature_importance", feature_importance)
            calibrated = bool(v2_bundle.get("calibrated", True))
            warning = None

            if confidence < 0.65:
                warning = f"Low calibrated prediction confidence ({confidence * 100:.1f}%). Input metadata may be underspecified."
            elif interface == "unknown" and device_type == "unknown":
                warning = "High uncertainty: Device interface and device type are missing; ADFI cannot assert physical hardware identity."
        except Exception as err:
            v2_bundle = None
            print(f"Warning: ADFI v2 evaluation error, falling back: {err}")

    if v2_bundle is None:
        input_df = pd.DataFrame([{
            "capacity_gb": capacity_gb,
            "interface": interface,
            "device_type": device_type,
            "filesystem": filesystem,
            "read_only": read_only,
            "manufacturer_vendor": vendor,
            "rota": 1 if "hdd" in device_type.lower() else 0,
            "health_status": health,
        }])
        model = load_model()
        if model is None:
            predicted_cat, confidence, warning = heuristic_fallback_predict(device_dict)
        else:
            try:
                probs = model.predict_proba(input_df)[0]
                classes = model.classes_
                max_idx = int(probs.argmax())
                predicted_cat = str(classes[max_idx])
                confidence = round(float(probs[max_idx]), 4)
                probabilities_map = {str(c): round(float(p), 4) for c, p in zip(classes, probs)}
                warning = None
                if confidence < 0.65:
                    warning = f"Low prediction confidence ({confidence * 100:.1f}%). Input metadata may be underspecified."
                elif interface == "unknown" and device_type == "unknown":
                    warning = "High uncertainty: Device interface and device type are missing."
            except Exception as err:
                predicted_cat, confidence, warning = heuristic_fallback_predict(device_dict)
                warning = f"Model evaluation fallback triggered: {str(err)}"

    if "Unknown" in predicted_cat or (interface == "unknown" and device_type == "unknown"):
        recognition_status = "UNKNOWN_DEVICE"
    elif confidence < 0.65 or completeness < 0.5:
        recognition_status = "LOW_CONFIDENCE"
    else:
        recognition_status = "RECOGNIZED"

    feature_attributes = {
        "capacity_gb": capacity_gb,
        "interface": interface,
        "device_type": device_type,
        "filesystem": filesystem,
        "read_only": bool(read_only),
        "manufacturer_vendor": vendor,
        "health_status": health,
        "metadata_completeness": completeness,
    }

    return {
        "predicted_category": predicted_cat,
        "confidence": confidence,
        "model_version": MODEL_VERSION,
        "is_simulated_data": True,
        "uncertainty_warning": warning,
        "input_attributes": json.dumps(feature_attributes),
        "feature_importance": json.dumps(feature_importance),
        "recognition_status": recognition_status,
        "metadata_completeness": completeness,
        "calibrated": calibrated,
        "probabilities_json": json.dumps(probabilities_map),
    }
