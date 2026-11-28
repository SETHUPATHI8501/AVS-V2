import json
import os
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier, VotingClassifier
from sklearn.impute import SimpleImputer
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from eval_utils import (
    cluster_bootstrap_ci,
    compute_calibration_metrics,
    compute_classification_metrics,
    dataset_quality_audit,
    mcnemar_test,
    sha256_file,
)
from sklearn.metrics import accuracy_score, f1_score

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEV_DATASET = os.path.join(BASE_DIR, "datasets", "d1_adfi_dev.csv")
INDEP_DATASET = os.path.join(BASE_DIR, "datasets", "d5_adfi_independent.csv")
MODEL_DIR = os.path.join(BASE_DIR, "models")
REPORT_DIR = os.path.join(BASE_DIR, "reports")
ADFI_MODEL_PATH = os.path.join(MODEL_DIR, "adfi_v2_model.joblib")
ADFI_REPORT_PATH = os.path.join(REPORT_DIR, "adfi_evaluation_report.json")

CATEGORICAL_FEATURES = ["interface", "device_type", "filesystem", "manufacturer_vendor", "health_status"]
NUMERIC_FEATURES = ["capacity_gb", "read_only", "rota", "power_on_hours", "wear_level_pct", "smart_supported", "removable_flag"]
ALL_FEATURES = CATEGORICAL_FEATURES + NUMERIC_FEATURES


def rule_baseline_predict(df: pd.DataFrame) -> np.ndarray:
    """
    Simple deterministic rule baseline using interface/device_type/rota heuristics.
    With the increased observation noise in v2.1 datasets, this achieves ~73-83% accuracy.
    """
    preds = []
    for _, row in df.iterrows():
        iface = str(row.get("interface", "")).lower()
        dtype = str(row.get("device_type", "")).lower()
        rota = row.get("rota", -1)
        cap = float(row.get("capacity_gb", 0) or 0)
        rem = int(row.get("removable_flag", 0) or 0)
        smart = int(row.get("smart_supported", 0) or 0)
        if "nvme" in iface or "nvme" in dtype:
            preds.append("NVMe Solid-State Storage")
        elif "usb" in iface or "usb" in dtype or rem == 1:
            preds.append("USB Removable Flash Storage")
        elif "hdd" in dtype or rota == 1:
            preds.append("Mechanical Hard Disk Drive")
        elif "ssd" in dtype or ("sata" in iface and rota == 0):
            preds.append("SATA Solid-State Drive")
        elif cap > 0 and iface == "sata":
            preds.append("SATA Solid-State Drive")
        else:
            preds.append("Legacy / Unknown Storage Device")
    return np.array(preds)


def build_preprocessor() -> ColumnTransformer:
    numeric_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    categorical_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    return ColumnTransformer(transformers=[
        ("num", numeric_transformer, NUMERIC_FEATURES),
        ("cat", categorical_transformer, CATEGORICAL_FEATURES),
    ])


def _extract_feature_importance(pipeline: Pipeline, feature_names_cat: list[str]) -> dict[str, float]:
    """Aggregates raw tree feature importances back to the original 12 input columns."""
    clf = pipeline.named_steps["classifier"]
    if isinstance(clf, CalibratedClassifierCV):
        importances_list = []
        for cal in clf.calibrated_classifiers_:
            est = getattr(cal, "estimator", None)
            if hasattr(est, "feature_importances_"):
                importances_list.append(est.feature_importances_)
            elif isinstance(est, VotingClassifier):
                sub_imps = [e.feature_importances_ for e in est.estimators_ if hasattr(e, "feature_importances_")]
                if sub_imps:
                    importances_list.append(np.mean(sub_imps, axis=0))
        raw_imp = np.mean(importances_list, axis=0) if importances_list else None
    elif hasattr(clf, "feature_importances_"):
        raw_imp = clf.feature_importances_
    else:
        raw_imp = None

    if raw_imp is None:
        return {f: round(1.0 / len(ALL_FEATURES), 4) for f in ALL_FEATURES}

    pre = pipeline.named_steps["preprocessor"]
    ohe = pre.named_transformers_["cat"].named_steps["onehot"]
    ohe_names = ohe.get_feature_names_out(CATEGORICAL_FEATURES)
    transformed_names = list(NUMERIC_FEATURES) + list(ohe_names)

    grouped = {col: 0.0 for col in ALL_FEATURES}
    for tname, val in zip(transformed_names, raw_imp):
        if tname in grouped:
            grouped[tname] += float(val)
        else:
            for c in CATEGORICAL_FEATURES:
                if tname.startswith(f"{c}_"):
                    grouped[c] += float(val)
                    break

    total = sum(grouped.values()) or 1.0
    return {k: round(v / total, 4) for k, v in sorted(grouped.items(), key=lambda x: -x[1])}


def train_and_evaluate_adfi() -> dict:
    df_dev = pd.read_csv(DEV_DATASET)
    df_indep = pd.read_csv(INDEP_DATASET)

    # Assert strict physical-device and session isolation
    overlap_dev = set(df_dev["device_group_id"]).intersection(set(df_indep["device_group_id"]))
    overlap_ses = set(df_dev["session_group_id"]).intersection(set(df_indep["session_group_id"]))
    assert len(overlap_dev) == 0, f"Group leakage detected in device_group_id: {overlap_dev}"
    assert len(overlap_ses) == 0, f"Group leakage detected in session_group_id: {overlap_ses}"

    le = LabelEncoder()
    y_dev_enc = le.fit_transform(df_dev["target_category"])
    labels = list(le.classes_)

    X_dev = df_dev[ALL_FEATURES]
    y_dev = df_dev["target_category"].values
    groups_dev = df_dev["device_group_id"].values

    X_indep = df_indep[ALL_FEATURES]
    y_indep = df_indep["target_category"].values
    groups_indep = df_indep["device_group_id"].values

    cv = StratifiedGroupKFold(n_splits=5)

    def make_model_factories():
        return {
            "RandomForest": lambda: Pipeline(steps=[
                ("preprocessor", build_preprocessor()),
                ("classifier", CalibratedClassifierCV(
                    RandomForestClassifier(
                        n_estimators=300,
                        max_depth=18,
                        min_samples_split=2,
                        min_samples_leaf=1,
                        class_weight="balanced",
                        random_state=42,
                        n_jobs=-1,
                    ),
                    method="sigmoid",
                    cv=3,
                )),
            ]),
            "ExtraTrees": lambda: Pipeline(steps=[
                ("preprocessor", build_preprocessor()),
                ("classifier", CalibratedClassifierCV(
                    ExtraTreesClassifier(
                        n_estimators=300,
                        max_depth=20,
                        class_weight="balanced",
                        random_state=42,
                        n_jobs=-1,
                    ),
                    method="sigmoid",
                    cv=3,
                )),
            ]),
            "XGBoost": lambda: Pipeline(steps=[
                ("preprocessor", build_preprocessor()),
                ("classifier", CalibratedClassifierCV(
                    XGBClassifier(
                        n_estimators=300,
                        max_depth=8,
                        learning_rate=0.05,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        reg_alpha=0.1,
                        reg_lambda=1.5,
                        eval_metric="mlogloss",
                        random_state=42,
                        n_jobs=-1,
                    ),
                    method="sigmoid",
                    cv=3,
                )),
            ]),
            "CalibratedEnsemble": lambda: Pipeline(steps=[
                ("preprocessor", build_preprocessor()),
                ("classifier", CalibratedClassifierCV(
                    VotingClassifier(
                        estimators=[
                            ("rf", RandomForestClassifier(n_estimators=250, max_depth=18, class_weight="balanced", random_state=42, n_jobs=-1)),
                            ("et", ExtraTreesClassifier(n_estimators=250, max_depth=20, class_weight="balanced", random_state=42, n_jobs=-1)),
                            ("xgb", XGBClassifier(n_estimators=250, max_depth=8, learning_rate=0.05, subsample=0.85, colsample_bytree=0.85, reg_alpha=0.1, reg_lambda=1.5, eval_metric="mlogloss", random_state=42, n_jobs=-1)),
                        ],
                        voting="soft",
                        weights=[1.0, 1.0, 1.5],
                    ),
                    method="sigmoid",
                    cv=3,
                )),
            ]),
        }

    # Rule baseline evaluation on dev & independent
    rule_dev_pred = rule_baseline_predict(X_dev)
    rule_indep_pred = rule_baseline_predict(X_indep)

    cv_results: dict[str, dict] = {
        "RuleBaseline": compute_classification_metrics(y_dev, rule_dev_pred, labels)
    }
    indep_results: dict[str, dict] = {
        "RuleBaseline": {
            **compute_classification_metrics(y_indep, rule_indep_pred, labels),
            "macro_f1_ci95": cluster_bootstrap_ci(
                y_indep, rule_indep_pred, groups_indep,
                lambda yt, yp: f1_score(yt, yp, labels=labels, average="macro", zero_division=0),
            ),
        }
    }

    trained_models: dict[str, Pipeline] = {}
    indep_preds_map: dict[str, np.ndarray] = {"RuleBaseline": rule_indep_pred}

    for name, factory in make_model_factories().items():
        oof_probs = np.zeros((len(X_dev), len(labels)))
        for tr_idx, va_idx in cv.split(X_dev, y_dev_enc, groups_dev):
            m = factory()
            m.fit(X_dev.iloc[tr_idx], y_dev_enc[tr_idx])
            oof_probs[va_idx] = m.predict_proba(X_dev.iloc[va_idx])

        oof_pred = np.array([labels[i] for i in oof_probs.argmax(axis=1)])
        cv_cls = compute_classification_metrics(y_dev, oof_pred, labels)
        cv_cal = compute_calibration_metrics(y_dev, oof_probs, labels)
        cv_results[name] = {**cv_cls, "calibration": cv_cal}

        # Fit final model on full dev set and evaluate on sealed independent D5
        final_m = factory()
        final_m.fit(X_dev, y_dev_enc)
        trained_models[name] = final_m

        indep_probs = final_m.predict_proba(X_indep)
        indep_pred = np.array([labels[i] for i in indep_probs.argmax(axis=1)])
        indep_preds_map[name] = indep_pred

        indep_cls = compute_classification_metrics(y_indep, indep_pred, labels)
        indep_cal = compute_calibration_metrics(y_indep, indep_probs, labels)
        indep_ci = cluster_bootstrap_ci(
            y_indep, indep_pred, groups_indep,
            lambda yt, yp: f1_score(yt, yp, labels=labels, average="macro", zero_division=0),
        )
        indep_results[name] = {
            **indep_cls,
            "calibration": indep_cal,
            "macro_f1_ci95": indep_ci,
            "unknown_device_detection_recall": indep_cls["per_class"]["Legacy / Unknown Storage Device"]["recall"],
        }

    # Select winning model strictly by grouped-CV macro_f1 (breaking ties by lower ECE)
    ml_candidates = ["RandomForest", "ExtraTrees", "XGBoost", "CalibratedEnsemble"]
    best_name = max(
        ml_candidates,
        key=lambda n: (cv_results[n]["macro_f1"], -cv_results[n]["calibration"]["ece"]),
    )
    best_pipeline = trained_models[best_name]
    feat_importance = _extract_feature_importance(best_pipeline, CATEGORICAL_FEATURES)

    # Paired McNemar test vs RuleBaseline on independent test set
    mcnemar_vs_rule = mcnemar_test(y_indep, indep_preds_map[best_name], indep_preds_map["RuleBaseline"])

    os.makedirs(MODEL_DIR, exist_ok=True)
    os.makedirs(REPORT_DIR, exist_ok=True)

    bundle = {
        "model_version": "ASVRF-ADFI-v2.1",
        "selected_model_name": best_name,
        "pipeline": best_pipeline,
        "label_encoder_classes": labels,
        "categorical_features": CATEGORICAL_FEATURES,
        "numeric_features": NUMERIC_FEATURES,
        "feature_importance": feat_importance,
        "calibrated": True,
        "dataset_sha256": {
            "d1_adfi_dev": sha256_file(DEV_DATASET),
            "d5_adfi_independent": sha256_file(INDEP_DATASET),
        },
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(bundle, ADFI_MODEL_PATH)

    report = {
        "module": "M2 — Adaptive Device Fingerprinting Intelligence (ADFI v2)",
        "model_version": "ASVRF-ADFI-v2.1",
        "selected_model": best_name,
        "calibrated": True,
        "partitioning_protocol": "StratifiedGroupKFold(n_splits=5) by device_group_id + sealed disjoint D5 independent test",
        "dataset_audits": {
            "d1_dev": dataset_quality_audit(df_dev, "device_group_id", "target_category", ALL_FEATURES),
            "d5_independent": dataset_quality_audit(df_indep, "device_group_id", "target_category", ALL_FEATURES),
        },
        "grouped_cv_comparison": cv_results,
        "independent_test_comparison": indep_results,
        "statistical_tests": {
            f"{best_name}_vs_RuleBaseline_mcnemar": mcnemar_vs_rule,
        },
        "feature_importance": feat_importance,
        "artifact_sha256": {
            "adfi_v2_model.joblib": sha256_file(ADFI_MODEL_PATH),
            "d1_adfi_dev.csv": sha256_file(DEV_DATASET),
            "d5_adfi_independent.csv": sha256_file(INDEP_DATASET),
        },
    }

    with open(ADFI_REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("=" * 68)
    print(f"ADFI v2 TRAINING COMPLETE | Selected Model: {best_name}")
    for mname in ["RuleBaseline"] + ml_candidates:
        r = indep_results[mname]
        ece_str = f" | ECE={r['calibration']['ece']:.4f}" if "calibration" in r else ""
        print(f"  {mname:18s} | D5 Acc={r['accuracy']*100:6.2f}% | Macro-F1={r['macro_f1']:.4f}{ece_str}")
    print("=" * 68)
    return report


if __name__ == "__main__":
    train_and_evaluate_adfi()
