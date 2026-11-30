import json
import numbers
import os
import re
from typing import Any, Dict, Tuple

import joblib
import pandas as pd

BASE_DIR = os.path.dirname(__file__)

MODEL_V1_PATH = os.path.join(
    BASE_DIR, "..", "ml", "models", "fingerprint_model.joblib"
)
MODEL_V2_PATH = os.path.join(
    BASE_DIR, "..", "ml", "models", "adfi_v2_model.joblib"
)
MODEL_V2_2_PATH = os.path.join(
    BASE_DIR, "..", "ml", "models", "adfi_v2_2_model.joblib"
)

MODEL_VERSION = "ASVRF-ADFI-v2.2"

_model_v1 = None
_model_v2_bundle = None
_model_v2_2_bundle = None


def _load_joblib(path: str):
    if not os.path.exists(path):
        return None

    try:
        return joblib.load(path)
    except Exception as exc:
        print(f"Warning: Could not load model '{path}': {exc}")
        return None


def load_v2_2_bundle():
    global _model_v2_2_bundle
    if _model_v2_2_bundle is None:
        _model_v2_2_bundle = _load_joblib(MODEL_V2_2_PATH)
    return _model_v2_2_bundle


def load_v2_bundle():
    """Loads the preserved ADFI v2.1 fallback bundle."""
    global _model_v2_bundle
    if _model_v2_bundle is None:
        _model_v2_bundle = _load_joblib(MODEL_V2_PATH)
    return _model_v2_bundle


def load_model():
    """Loads the original v1 fingerprint model."""
    global _model_v1
    if _model_v1 is None:
        _model_v1 = _load_joblib(MODEL_V1_PATH)
    return _model_v1


def parse_capacity_to_gb(capacity_str: str) -> float:
    if not capacity_str:
        return 0.0

    match = re.search(r"([\d.]+)\s*([A-Za-z]+)", str(capacity_str))
    if not match:
        return 0.0

    try:
        value = float(match.group(1))
    except ValueError:
        return 0.0

    unit = match.group(2).upper()

    if "TB" in unit:
        return value * 1024.0
    if "GB" in unit:
        return value
    if "MB" in unit:
        return value / 1024.0
    if "PB" in unit:
        return value * 1024.0 * 1024.0

    return value


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)

    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "supported", "enabled"}:
        return True
    if normalized in {"0", "false", "no", "unsupported", "disabled", ""}:
        return False
    return default


def _as_number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if pd.notna(result) else default
    except (TypeError, ValueError):
        return default


def _load_raw_metadata(device_dict: Dict[str, Any]) -> Dict[str, Any]:
    raw = device_dict.get("raw_metadata")

    if isinstance(raw, dict):
        return raw

    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}

    return {}


def _compute_completeness(device_dict: Dict[str, Any]) -> float:
    if device_dict.get("metadata_completeness") is not None:
        return max(0.0, min(1.0, _as_number(
            device_dict["metadata_completeness"]
        )))

    keys = [
        "model", "manufacturer", "device_type", "capacity",
        "interface", "filesystem", "health_info"
    ]

    known = sum(
        1 for key in keys
        if str(device_dict.get(key) or "").strip().lower()
        not in {"", "unknown", "n/a", "none"}
    )

    return round(known / len(keys), 3)


def _build_features(device_dict: Dict[str, Any]) -> Dict[str, Any]:
    raw_meta = _load_raw_metadata(device_dict)

    interface = str(device_dict.get("interface") or "unknown")
    device_type = str(device_dict.get("device_type") or "unknown")
    filesystem = str(device_dict.get("filesystem") or "unknown")
    health = str(device_dict.get("health_info") or "Unknown")

    interface_lower = interface.lower()
    type_lower = device_type.lower()

    vendor = (
        device_dict.get("manufacturer")
        or device_dict.get("model")
        or "Unknown"
    )

    is_hdd = (
        "hdd" in type_lower
        or "hard disk" in type_lower
        or "mechanical" in type_lower
    )

    is_removable = (
        "usb" in interface_lower
        or "usb" in type_lower
        or _as_bool(raw_meta.get("removable_flag"))
    )

    default_rota = 1 if is_hdd else (
        -1 if type_lower == "unknown" else 0
    )

    rota = _as_number(
        raw_meta.get("rota", device_dict.get("rota", default_rota)),
        default_rota
    )

    smart_default = (
        health.lower() != "unknown"
        and "usb" not in interface_lower
    )

    return {
        "interface": interface,
        "device_type": device_type,
        "filesystem": filesystem,
        "manufacturer_vendor": str(vendor),
        "health_status": health,
        "capacity_gb": parse_capacity_to_gb(
            device_dict.get("capacity", "")
        ),
        "read_only": int(_as_bool(device_dict.get("read_only"))),
        "rota": rota,
        "power_on_hours": _as_number(
            raw_meta.get("power_on_hours", 0)
        ),
        "wear_level_pct": _as_number(
            raw_meta.get("wear_level_pct", 0)
        ),
        "smart_supported": int(_as_bool(
            raw_meta.get("smart_supported"),
            smart_default
        )),
        "removable_flag": int(_as_bool(
            raw_meta.get("removable_flag"),
            is_removable
        )),
    }


def heuristic_fallback_predict(
    features: Dict[str, Any]
) -> Tuple[str, float, str | None]:

    dev_type = str(features.get("device_type") or "").lower()
    interface = str(features.get("interface") or "").lower()
    name = str(features.get("name") or "").lower()
    model = str(features.get("model") or "").lower()

    warning = (
        "ML models unavailable. Classification generated using "
        "rule-based fallback."
    )

    if any("nvme" in x for x in (interface, dev_type, name, model)):
        return "NVMe Solid-State Storage", 0.85, warning

    if "usb" in interface or "usb" in dev_type:
        return "USB Removable Flash Storage", 0.82, warning

    if (
        "hdd" in dev_type
        or "hard disk" in dev_type
        or "mechanical" in dev_type
        or _as_bool(features.get("rota") == 1)
    ):
        return "Mechanical Hard Disk Drive", 0.80, warning

    if "ssd" in dev_type or "sata" in interface:
        return "SATA Solid-State Drive", 0.80, warning

    return (
        "Legacy / Unknown Storage Device",
        0.50,
        f"{warning} Input characteristics are underspecified."
    )


def _normalize_v2_2_features(
    bundle: Dict[str, Any],
    feature_values: Dict[str, Any]
) -> Dict[str, Any]:
    """Match v2.2 categorical inputs to the model's learned vocabulary."""

    pipeline = bundle.get("pipeline")
    calibrated_estimators = getattr(
        pipeline, "calibrated_classifiers_", []
    )

    if not calibrated_estimators:
        raise ValueError(
            "Cannot inspect v2.2 calibrated estimator vocabulary."
        )

    estimator = getattr(calibrated_estimators[0], "estimator", None)
    if estimator is None or not hasattr(estimator, "named_steps"):
        raise ValueError("Cannot access v2.2 preprocessing pipeline.")

    preprocessor = estimator.named_steps.get("preprocessor")
    if preprocessor is None:
        raise ValueError("v2.2 preprocessor is missing.")

    categorical_transformer = next(
        (
            item for item in preprocessor.transformers_
            if item[0] == "cat"
        ),
        None
    )
    if categorical_transformer is None:
        raise ValueError("v2.2 categorical transformer is missing.")

    encoder = categorical_transformer[1].named_steps.get("onehot")
    if encoder is None or not hasattr(encoder, "categories_"):
        raise ValueError("Cannot access v2.2 learned categories.")

    columns = list(categorical_transformer[2])
    if len(columns) != len(encoder.categories_):
        raise ValueError("v2.2 categorical schema does not match encoder.")

    normalized = dict(feature_values)

    for column, categories in zip(columns, encoder.categories_):
        value = normalized.get(column)
        if not isinstance(value, str):
            continue

        vocabulary = {
            str(category).strip().casefold(): str(category)
            for category in categories
        }
        key = value.strip().casefold()

        if key in vocabulary:
            normalized[column] = vocabulary[key]

    return normalized


def _predict_from_bundle(
    bundle: Dict[str, Any],
    feature_values: Dict[str, Any]
) -> Dict[str, Any]:
    """Predict using a calibrated ADFI bundle with validated class mapping."""

    pipeline = bundle.get("pipeline")
    labels = bundle.get("label_encoder_classes")

    if pipeline is None or not labels:
        raise ValueError("Bundle is missing pipeline or label classes.")

    categorical = bundle.get("categorical_features", [])
    numeric = bundle.get("numeric_features", [])
    expected_features = list(categorical) + list(numeric)

    if not expected_features:
        raise ValueError("Bundle does not define its feature schema.")

    missing = [
        name for name in expected_features
        if name not in feature_values
    ]

    if missing:
        raise ValueError(f"Missing model features: {missing}")

    model_features = feature_values

    if bundle.get("model_version") == "ASVRF-ADFI-v2.2":
        model_features = _normalize_v2_2_features(
            bundle, feature_values
        )

    input_df = pd.DataFrame(
        [{name: model_features[name] for name in expected_features}],
        columns=expected_features
    )

    probabilities = pipeline.predict_proba(input_df)[0]
    model_classes = list(pipeline.classes_)

    if len(probabilities) != len(model_classes):
        raise ValueError("Probability and class counts do not match.")

    if all(
        isinstance(value, numbers.Integral)
        or (
            isinstance(value, numbers.Real)
            and float(value).is_integer()
        )
        for value in model_classes
    ):
        mapped_classes = []

        for value in model_classes:
            index = int(value)
            if value != index or index < 0 or index >= len(labels):
                raise ValueError("Invalid encoded model class index.")
            mapped_classes.append(str(labels[index]))

    else:
        mapped_classes = [str(value) for value in model_classes]

        if not set(mapped_classes).issubset(set(map(str, labels))):
            raise ValueError("Model classes do not match bundle labels.")

    probability_map = {
        category: round(float(probability), 6)
        for category, probability in zip(
            mapped_classes, probabilities
        )
    }

    best_category = max(
        probability_map,
        key=probability_map.get
    )

    confidence = probability_map[best_category]

    return {
        "predicted_category": best_category,
        "confidence": round(confidence, 4),
        "probabilities": probability_map,
        "feature_importance": bundle.get("feature_importance", {}),
        "calibrated": bool(bundle.get("calibrated", False)),
        "model_version": bundle.get("model_version", "ADFI-UNKNOWN"),
    }


def predict_device_fingerprint(
    device_dict: Dict[str, Any],
    prefer_v2: bool = True
) -> Dict[str, Any]:
    """
    Predict device category using ADFI v2.2, v2.1, v1,
    or the rule-based fallback.
    """

    feature_values = _build_features(device_dict)
    completeness = _compute_completeness(device_dict)

    predicted_cat = None
    confidence = 0.0
    warning = None
    probabilities_map = {}
    calibrated = False
    model_version = "HEURISTIC-FALLBACK"

    feature_importance = {
        "device_type": 0.35,
        "interface": 0.30,
        "capacity_gb": 0.20,
        "filesystem": 0.10,
        "manufacturer_vendor": 0.05,
    }

    if prefer_v2:
        candidates = [
            ("v2.2", load_v2_2_bundle),
            ("v2.1", load_v2_bundle),
        ]

        for version, loader in candidates:
            try:
                bundle = loader()

                if bundle is None:
                    continue

                result = _predict_from_bundle(
                    bundle, feature_values
                )

                predicted_cat = result["predicted_category"]
                confidence = result["confidence"]
                probabilities_map = result["probabilities"]
                feature_importance = result["feature_importance"]
                calibrated = result["calibrated"]
                model_version = result["model_version"]

                if confidence < 0.65:
                    warning = (
                        f"Low prediction confidence "
                        f"({confidence * 100:.1f}%). "
                        "Input metadata may be underspecified."
                    )

                elif (
                    feature_values["interface"].lower() == "unknown"
                    and feature_values["device_type"].lower() == "unknown"
                ):
                    warning = (
                        "High uncertainty: interface and device type "
                        "are missing. Physical hardware identity "
                        "cannot be asserted."
                    )

                break

            except Exception as exc:
                print(
                    f"Warning: ADFI {version} prediction failed: {exc}"
                )
                warning = (
                    f"ADFI {version} prediction failed; "
                    "trying the next available fallback."
                )

    if predicted_cat is None:
        try:
            model = load_model()
        except Exception as exc:
            print(f"Warning: V1 model loading failed: {exc}")
            model = None

        if model is not None:
            try:
                v1_features = {
                    "capacity_gb": feature_values["capacity_gb"],
                    "interface": feature_values["interface"],
                    "device_type": feature_values["device_type"],
                    "filesystem": feature_values["filesystem"],
                    "read_only": feature_values["read_only"],
                    "manufacturer_vendor": feature_values[
                        "manufacturer_vendor"
                    ],
                    "rota": feature_values["rota"],
                    "health_status": feature_values["health_status"],
                }

                input_df = pd.DataFrame([v1_features])
                probs = model.predict_proba(input_df)[0]
                classes = list(model.classes_)

                if len(probs) != len(classes):
                    raise ValueError("V1 probability/class mismatch.")

                probabilities_map = {
                    str(category): round(float(probability), 6)
                    for category, probability in zip(classes, probs)
                }

                predicted_cat = max(
                    probabilities_map,
                    key=probabilities_map.get
                )

                confidence = round(
                    probabilities_map[predicted_cat], 4
                )

                model_version = "ASVRF-Fingerprint-v1"
                calibrated = False
                warning = (
                    "ADFI v2 models unavailable or failed. "
                    "Original v1 model used."
                )

            except Exception as exc:
                print(f"Warning: V1 prediction failed: {exc}")
                predicted_cat = None

    if predicted_cat is None:
        predicted_cat, confidence, heuristic_warning = (
            heuristic_fallback_predict(device_dict)
        )
        warning = (
            f"{warning} {heuristic_warning}"
            if warning else heuristic_warning
        )
        model_version = "HEURISTIC-FALLBACK"
        calibrated = False
        probabilities_map = {}

    if (
        "Unknown" in predicted_cat
        or (
            feature_values["interface"].lower() == "unknown"
            and feature_values["device_type"].lower() == "unknown"
        )
    ):
        recognition_status = "UNKNOWN_DEVICE"

    elif confidence < 0.65 or completeness < 0.5:
        recognition_status = "LOW_CONFIDENCE"

    else:
        recognition_status = "RECOGNIZED"

    if warning is None and completeness < 0.5:
        warning = (
            "Metadata completeness is low. "
            "Device classification should be treated cautiously."
        )

    feature_attributes = {
        **feature_values,
        "metadata_completeness": completeness,
    }

    return {
        "predicted_category": predicted_cat,
        "confidence": confidence,
        "model_version": model_version,
        "is_simulated_data": True,
        "uncertainty_warning": warning,
        "input_attributes": json.dumps(
            feature_attributes, default=str
        ),
        "feature_importance": json.dumps(
            feature_importance, default=str
        ),
        "recognition_status": recognition_status,
        "metadata_completeness": completeness,
        "calibrated": calibrated,
        "probabilities_json": json.dumps(
            probabilities_map, default=str
        ),
    }
