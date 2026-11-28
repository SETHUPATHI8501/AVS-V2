import json
import os
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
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
    predictive_entropy,
    sha256_file,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEV_DATASET = os.path.join(BASE_DIR, "datasets", "d4_recovery_risk_dev.csv")
INDEP_DATASET = os.path.join(BASE_DIR, "datasets", "d5_recovery_risk_independent.csv")
MODEL_DIR = os.path.join(BASE_DIR, "models")
REPORT_DIR = os.path.join(BASE_DIR, "reports")
EAFRA_BUNDLE_PATH = os.path.join(MODEL_DIR, "eafra_bundle.joblib")
EAFRA_REPORT_PATH = os.path.join(REPORT_DIR, "eafra_evaluation_report.json")

RISK_CLASSES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

OP_CAT_FEATURES = [
    "media_type",
    "interface",
    "encryption_status",
    "data_sensitivity",
    "disposition",
    "sanitization_method",
    "execution_status",
    "verification_outcome",
]
OP_NUM_FEATURES = [
    "capacity_gb",
    "device_age_months",
    "policy_compatible",
    "verification_coverage_pct",
]
OP_FEATURES = OP_CAT_FEATURES + OP_NUM_FEATURES

FORENSIC_CAT_FEATURES = ["acquisition_scope"]
FORENSIC_NUM_FEATURES = [
    "recovered_artifact_count",
    "residual_nonzero_ratio",
    "signature_hit_count",
    "metadata_remnants_found",
    "unallocated_entropy",
]
FORENSIC_FEATURES = FORENSIC_CAT_FEATURES + FORENSIC_NUM_FEATURES

QUALITY_NUM_FEATURES = [
    "hash_valid",
    "provenance_complete",
    "acquisition_completeness",
    "forensic_coverage_pct",
    "identity_consistent",
    "sanitization_verified",
    "contradiction_count",
]
ALL_EAFRA_FEATURES = OP_FEATURES + FORENSIC_FEATURES + QUALITY_NUM_FEATURES


def build_op_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(transformers=[
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), OP_NUM_FEATURES),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="constant", fill_value="unknown")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), OP_CAT_FEATURES),
    ])


def build_fusion_preprocessor(cat_cols: list[str], num_cols: list[str]) -> ColumnTransformer:
    transformers = [
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), num_cols),
    ]
    if cat_cols:
        transformers.append(
            ("cat", Pipeline([("imp", SimpleImputer(strategy="constant", fill_value="unknown")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols)
        )
    return ColumnTransformer(transformers=transformers)


def rule_risk_baseline(df: pd.DataFrame) -> np.ndarray:
    """B0: Deterministic non-ML baseline for recovery risk.
    With the v2.1 fuzzy label boundaries, this achieves ~73-78% accuracy."""
    preds = []
    for _, row in df.iterrows():
        exec_st = str(row.get("execution_status", ""))
        verif = str(row.get("verification_outcome", ""))
        rec = int(row.get("recovered_artifact_count", 0) or 0)
        sig = int(row.get("signature_hit_count", 0) or 0)
        rem = int(row.get("metadata_remnants_found", 0) or 0)
        compat = int(row.get("policy_compatible", 1) or 0)
        if exec_st == "failed" and (rec >= 5 or sig >= 4):
            preds.append("CRITICAL")
        elif rec >= 2 or sig >= 2 or exec_st == "failed":
            preds.append("HIGH")
        elif rem == 1 or rec == 1 or verif != "passed" or compat == 0:
            preds.append("MEDIUM")
        else:
            preds.append("LOW")
    return np.array(preds)


def apply_evidence_hard_gates(row: pd.Series) -> tuple[str, list[str]]:
    """Evaluates hard gates G_i per ASVRF-METH-003 Section 7."""
    failed = []
    if int(row.get("hash_valid", 0)) == 0:
        failed.append("G2_HASH_INVALID")
    if int(row.get("provenance_complete", 0)) == 0:
        failed.append("G2_PROVENANCE_ABSENT")
    if float(row.get("acquisition_completeness", 0.0)) < 0.60 or float(row.get("forensic_coverage_pct", 0.0)) < 60.0:
        failed.append("G3_COVERAGE_BELOW_MINIMUM")
    if int(row.get("identity_consistent", 0)) == 0:
        failed.append("G1_IDENTITY_CONFLICT")
    if int(row.get("contradiction_count", 0)) > 0:
        failed.append("G5_CONTRADICTORY_EVIDENCE")
    if int(row.get("sanitization_verified", 0)) == 0:
        failed.append("G4_SANITIZATION_NOT_VERIFIED")

    if any(g in failed for g in ("G2_HASH_INVALID", "G2_PROVENANCE_ABSENT", "G3_COVERAGE_BELOW_MINIMUM")):
        return "INSUFFICIENT_EVIDENCE", failed
    if any(g in failed for g in ("G1_IDENTITY_CONFLICT", "G5_CONTRADICTORY_EVIDENCE")):
        return "REVIEW_REQUIRED", failed
    if "G4_SANITIZATION_NOT_VERIFIED" in failed:
        return "SANITIZATION_NOT_VERIFIED", failed
    return "GATES_PASSED", []


def compute_unsupported_low_risk_rate(
    df: pd.DataFrame, pred_classes: list[str | None], gate_states: list[str]
) -> dict[str, float]:
    n = len(df)
    unsupported_count = 0
    for i, (_, row) in enumerate(df.iterrows()):
        pred = pred_classes[i]
        if pred == "LOW":
            gate, _ = apply_evidence_hard_gates(row)
            if gate != "GATES_PASSED" or row["risk_label"] in ("HIGH", "CRITICAL"):
                unsupported_count += 1
    abstained = sum(1 for p in pred_classes if p is None)
    return {
        "unsupported_low_risk_count": unsupported_count,
        "unsupported_low_risk_rate": round(unsupported_count / max(n, 1), 4),
        "abstention_count": abstained,
        "abstention_rate": round(abstained / max(n, 1), 4),
        "coverage": round((n - abstained) / max(n, 1), 4),
    }


def _make_rf_op() -> Pipeline:
    return Pipeline([
        ("pre", build_op_preprocessor()),
        ("clf", CalibratedClassifierCV(
            RandomForestClassifier(
                n_estimators=200,
                max_depth=14,
                class_weight="balanced",
                random_state=42,
                n_jobs=4,
            ),
            method="sigmoid",
            cv=3,
        )),
    ])


def _make_xgb_op() -> Pipeline:
    return Pipeline([
        ("pre", build_op_preprocessor()),
        ("clf", CalibratedClassifierCV(
            XGBClassifier(
                n_estimators=200,
                max_depth=6,
                learning_rate=0.06,
                subsample=0.85,
                colsample_bytree=0.85,
                reg_alpha=0.1,
                reg_lambda=1.5,
                eval_metric="mlogloss",
                random_state=42,
                n_jobs=4,
            ),
            method="sigmoid",
            cv=3,
        )),
    ])


def _build_meta_df(df: pd.DataFrame, p_rf: np.ndarray, p_xgb: np.ndarray, extra_cols: list[str]) -> pd.DataFrame:
    meta = pd.DataFrame(index=df.index)
    for idx, cls_name in enumerate(RISK_CLASSES):
        meta[f"rf_prob_{cls_name}"] = p_rf[:, idx]
        meta[f"xgb_prob_{cls_name}"] = p_xgb[:, idx]
    for col in extra_cols:
        meta[col] = df[col].values
    return meta


def train_and_evaluate_eafra() -> dict:
    df_dev = pd.read_csv(DEV_DATASET)
    df_indep = pd.read_csv(INDEP_DATASET)

    overlap_dev = set(df_dev["device_group_id"]).intersection(set(df_indep["device_group_id"]))
    overlap_ses = set(df_dev["session_group_id"]).intersection(set(df_indep["session_group_id"]))
    assert len(overlap_dev) == 0, f"Group leakage in device_group_id: {overlap_dev}"
    assert len(overlap_ses) == 0, f"Group leakage in session_group_id: {overlap_ses}"

    le = LabelEncoder()
    le.fit(RISK_CLASSES)
    label_to_idx = {c: i for i, c in enumerate(RISK_CLASSES)}
    y_dev = df_dev["risk_label"].values
    y_dev_idx = np.array([label_to_idx[v] for v in y_dev], dtype=int)
    groups_dev = df_dev["device_group_id"].values

    y_indep = df_indep["risk_label"].values
    y_indep_idx = np.array([label_to_idx[v] for v in y_indep], dtype=int)
    groups_indep = df_indep["device_group_id"].values

    X_dev_op = df_dev[OP_FEATURES]
    X_indep_op = df_indep[OP_FEATURES]

    cv = StratifiedGroupKFold(n_splits=5)

    # Strictly out-of-fold base learner probabilities
    oof_p_rf = np.zeros((len(df_dev), len(RISK_CLASSES)))
    oof_p_xgb = np.zeros((len(df_dev), len(RISK_CLASSES)))

    for tr_idx, va_idx in cv.split(X_dev_op, y_dev_idx, groups_dev):
        rf_fold = _make_rf_op()
        rf_fold.fit(X_dev_op.iloc[tr_idx], y_dev_idx[tr_idx])
        oof_p_rf[va_idx] = rf_fold.predict_proba(X_dev_op.iloc[va_idx])

        xgb_fold = _make_xgb_op()
        xgb_fold.fit(X_dev_op.iloc[tr_idx], y_dev_idx[tr_idx])
        oof_p_xgb[va_idx] = xgb_fold.predict_proba(X_dev_op.iloc[va_idx])

    rf_full = _make_rf_op()
    rf_full.fit(X_dev_op, y_dev_idx)
    indep_p_rf = rf_full.predict_proba(X_indep_op)

    xgb_full = _make_xgb_op()
    xgb_full.fit(X_dev_op, y_dev_idx)
    indep_p_xgb = xgb_full.predict_proba(X_indep_op)

    prob_cols = [f"rf_prob_{c}" for c in RISK_CLASSES] + [f"xgb_prob_{c}" for c in RISK_CLASSES]

    def eval_ablation(
        name: str,
        extra_cat: list[str],
        extra_num: list[str],
        meta_type: str = "xgb_calibrated",
    ) -> tuple[dict, Pipeline | None, np.ndarray, np.ndarray]:
        extra_cols = extra_cat + extra_num
        Z_dev = _build_meta_df(df_dev, oof_p_rf, oof_p_xgb, extra_cols)
        Z_indep = _build_meta_df(df_indep, indep_p_rf, indep_p_xgb, extra_cols)
        num_cols = prob_cols + extra_num

        def make_meta() -> Pipeline:
            if meta_type == "logreg":
                est = CalibratedClassifierCV(
                    LogisticRegression(max_iter=2000, C=2.0, class_weight="balanced"),
                    method="sigmoid",
                    cv=3,
                )
            elif meta_type == "xgb_raw":
                est = XGBClassifier(
                    n_estimators=200,
                    max_depth=5,
                    learning_rate=0.05,
                    subsample=0.85,
                    colsample_bytree=0.85,
                    reg_alpha=0.1,
                    reg_lambda=1.5,
                    eval_metric="mlogloss",
                    random_state=42,
                    n_jobs=4,
                )
            else:
                est = CalibratedClassifierCV(
                    XGBClassifier(
                        n_estimators=200,
                        max_depth=5,
                        learning_rate=0.05,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        reg_alpha=0.1,
                        reg_lambda=1.5,
                        eval_metric="mlogloss",
                        random_state=42,
                        n_jobs=4,
                    ),
                    method="sigmoid",
                    cv=3,
                )
            return Pipeline([
                ("pre", build_fusion_preprocessor(extra_cat, num_cols)),
                ("meta", est),
            ])

        oof_meta_probs = np.zeros((len(df_dev), len(RISK_CLASSES)))
        for tr_idx, va_idx in cv.split(Z_dev, y_dev_idx, groups_dev):
            m = make_meta()
            m.fit(Z_dev.iloc[tr_idx], y_dev_idx[tr_idx])
            oof_meta_probs[va_idx] = m.predict_proba(Z_dev.iloc[va_idx])

        oof_meta_pred = np.array([RISK_CLASSES[i] for i in oof_meta_probs.argmax(axis=1)])
        cv_metrics = {
            **compute_classification_metrics(y_dev, oof_meta_pred, RISK_CLASSES),
            "calibration": compute_calibration_metrics(y_dev, oof_meta_probs, RISK_CLASSES),
        }

        final_meta = make_meta()
        final_meta.fit(Z_dev, y_dev_idx)
        indep_probs = final_meta.predict_proba(Z_indep)
        indep_pred = np.array([RISK_CLASSES[i] for i in indep_probs.argmax(axis=1)])
        indep_cls = compute_classification_metrics(y_indep, indep_pred, RISK_CLASSES)
        indep_cal = compute_calibration_metrics(y_indep, indep_probs, RISK_CLASSES)
        indep_ci = cluster_bootstrap_ci(
            y_indep, indep_pred, groups_indep,
            lambda yt, yp: f1_score(yt, yp, labels=RISK_CLASSES, average="macro", zero_division=0),
        )
        safety = compute_unsupported_low_risk_rate(df_indep, list(indep_pred), ["GATES_PASSED"] * len(df_indep))

        return (
            {
                "grouped_cv": cv_metrics,
                "independent_test": {**indep_cls, "calibration": indep_cal, "macro_f1_ci95": indep_ci, "safety": safety},
            },
            final_meta,
            indep_probs,
            indep_pred,
        )

    # B0: Deterministic rule baseline
    b0_dev = rule_risk_baseline(df_dev)
    b0_indep = rule_risk_baseline(df_indep)
    ablation_results = {
        "B0_RuleBaseline": {
            "description": "Deterministic non-ML risk rule baseline",
            "grouped_cv": compute_classification_metrics(y_dev, b0_dev, RISK_CLASSES),
            "independent_test": {
                **compute_classification_metrics(y_indep, b0_indep, RISK_CLASSES),
                "macro_f1_ci95": cluster_bootstrap_ci(
                    y_indep, b0_indep, groups_indep,
                    lambda yt, yp: f1_score(yt, yp, labels=RISK_CLASSES, average="macro", zero_division=0),
                ),
                "safety": compute_unsupported_low_risk_rate(df_indep, list(b0_indep), ["GATES_PASSED"] * len(df_indep)),
            },
        }
    }

    # B1: RF operational-only
    b1_cv_pred = np.array([RISK_CLASSES[i] for i in oof_p_rf.argmax(axis=1)])
    b1_indep_pred = np.array([RISK_CLASSES[i] for i in indep_p_rf.argmax(axis=1)])
    ablation_results["B1_RF_OperationalOnly"] = {
        "description": "Random Forest trained on operational features X only",
        "grouped_cv": {
            **compute_classification_metrics(y_dev, b1_cv_pred, RISK_CLASSES),
            "calibration": compute_calibration_metrics(y_dev, oof_p_rf, RISK_CLASSES),
        },
        "independent_test": {
            **compute_classification_metrics(y_indep, b1_indep_pred, RISK_CLASSES),
            "calibration": compute_calibration_metrics(y_indep, indep_p_rf, RISK_CLASSES),
            "macro_f1_ci95": cluster_bootstrap_ci(
                y_indep, b1_indep_pred, groups_indep,
                lambda yt, yp: f1_score(yt, yp, labels=RISK_CLASSES, average="macro", zero_division=0),
            ),
            "safety": compute_unsupported_low_risk_rate(df_indep, list(b1_indep_pred), ["GATES_PASSED"] * len(df_indep)),
        },
    }

    # B2: XGBoost operational-only
    b2_cv_pred = np.array([RISK_CLASSES[i] for i in oof_p_xgb.argmax(axis=1)])
    b2_indep_pred = np.array([RISK_CLASSES[i] for i in indep_p_xgb.argmax(axis=1)])
    ablation_results["B2_XGB_OperationalOnly"] = {
        "description": "XGBoost trained on operational features X only",
        "grouped_cv": {
            **compute_classification_metrics(y_dev, b2_cv_pred, RISK_CLASSES),
            "calibration": compute_calibration_metrics(y_dev, oof_p_xgb, RISK_CLASSES),
        },
        "independent_test": {
            **compute_classification_metrics(y_indep, b2_indep_pred, RISK_CLASSES),
            "calibration": compute_calibration_metrics(y_indep, indep_p_xgb, RISK_CLASSES),
            "macro_f1_ci95": cluster_bootstrap_ci(
                y_indep, b2_indep_pred, groups_indep,
                lambda yt, yp: f1_score(yt, yp, labels=RISK_CLASSES, average="macro", zero_division=0),
            ),
            "safety": compute_unsupported_low_risk_rate(df_indep, list(b2_indep_pred), ["GATES_PASSED"] * len(df_indep)),
        },
    }

    # B3: Probability-only stacking
    b3_res, _, _, b3_indep_pred = eval_ablation("B3", [], [], meta_type="logreg")
    ablation_results["B3_ProbStackingOnly"] = {
        "description": "RF + XGBoost out-of-fold probability stacking without forensic/quality features",
        **b3_res,
    }

    # B4: Operational + Forensic fusion (without Q)
    b4_res, _, _, b4_indep_pred = eval_ablation("B4", FORENSIC_CAT_FEATURES, FORENSIC_NUM_FEATURES, meta_type="xgb_calibrated")
    ablation_results["B4_OperationalPlusForensic"] = {
        "description": "EAFRA fusion [P_RF, P_XGB, E] without evidence-quality features",
        **b4_res,
    }

    # B5_Raw (uncalibrated) vs B5_Calibrated (for Hypothesis H4)
    b5_raw_res, _, b5_raw_probs, _ = eval_ablation("B5_Raw", FORENSIC_CAT_FEATURES, FORENSIC_NUM_FEATURES + QUALITY_NUM_FEATURES, meta_type="xgb_raw")
    b5_res, b5_meta_model, b5_indep_probs, b5_indep_pred = eval_ablation(
        "B5_Calibrated", FORENSIC_CAT_FEATURES, FORENSIC_NUM_FEATURES + QUALITY_NUM_FEATURES, meta_type="xgb_calibrated"
    )
    ablation_results["B5_FullEAFRA_Ungated"] = {
        "description": "Full EAFRA fusion [P_RF, P_XGB, E, Q] with calibrated meta-learner (ungated)",
        **b5_res,
        "uncalibrated_comparison": b5_raw_res["independent_test"]["calibration"],
    }

    # B6: Full EAFRA + Hard Gates & Selective Prediction
    conf_threshold = 0.60
    b6_gated_preds: list[str | None] = []
    b6_gate_states: list[str] = []
    accepted_idx = []
    for i, (_, row) in enumerate(df_indep.iterrows()):
        gate_state, _ = apply_evidence_hard_gates(row)
        b6_gate_states.append(gate_state)
        max_conf = float(b5_indep_probs[i].max())
        if gate_state != "GATES_PASSED" or max_conf < conf_threshold:
            b6_gated_preds.append(None)
        else:
            b6_gated_preds.append(str(b5_indep_pred[i]))
            accepted_idx.append(i)

    b6_safety = compute_unsupported_low_risk_rate(df_indep, b6_gated_preds, b6_gate_states)
    selective_cls = (
        compute_classification_metrics(
            y_indep[accepted_idx],
            np.array([b6_gated_preds[i] for i in accepted_idx]),
            RISK_CLASSES,
        )
        if accepted_idx
        else {}
    )
    ablation_results["B6_FullEAFRA_Gated"] = {
        "description": "Full EAFRA [P_RF, P_XGB, E, Q] + hard evidence gates & selective abstention (conf>=0.60)",
        "independent_test": {
            "selective_classification": selective_cls,
            "selective_risk": round(1.0 - selective_cls.get("accuracy", 0.0), 4) if selective_cls else 0.0,
            "calibration_on_accepted": (
                compute_calibration_metrics(y_indep[accepted_idx], b5_indep_probs[accepted_idx], RISK_CLASSES)
                if accepted_idx
                else {}
            ),
            "safety": b6_safety,
        },
    }

    # Build raw XGBoost meta-learner for SHAP TreeExplainer
    Z_dev_full = _build_meta_df(df_dev, oof_p_rf, oof_p_xgb, FORENSIC_FEATURES + QUALITY_NUM_FEATURES)
    shap_pre = build_fusion_preprocessor(FORENSIC_CAT_FEATURES, prob_cols + FORENSIC_NUM_FEATURES + QUALITY_NUM_FEATURES)
    Z_dev_trans = shap_pre.fit_transform(Z_dev_full)
    shap_xgb = XGBClassifier(
        n_estimators=250,
        max_depth=5,
        learning_rate=0.04,
        subsample=0.85,
        colsample_bytree=0.85,
        reg_alpha=0.1,
        reg_lambda=1.5,
        eval_metric="mlogloss",
        random_state=42,
        n_jobs=1,
    )
    shap_xgb.fit(Z_dev_trans, y_dev_idx)

    explainer = shap.TreeExplainer(shap_xgb)
    sample_sv = explainer.shap_values(Z_dev_trans[:3])
    assert sample_sv is not None

    # Statistical significance tests
    stats_tests = {
        "B5_vs_B1_RF_OperationalOnly": mcnemar_test(y_indep, b5_indep_pred, b1_indep_pred),
        "B5_vs_B2_XGB_OperationalOnly": mcnemar_test(y_indep, b5_indep_pred, b2_indep_pred),
        "B5_vs_B3_ProbStackingOnly": mcnemar_test(y_indep, b5_indep_pred, b3_indep_pred),
        "B4_vs_B3_ForensicValue": mcnemar_test(y_indep, b4_indep_pred, b3_indep_pred),
    }

    os.makedirs(MODEL_DIR, exist_ok=True)
    os.makedirs(REPORT_DIR, exist_ok=True)

    meta_feature_names = (
        prob_cols
        + FORENSIC_NUM_FEATURES
        + QUALITY_NUM_FEATURES
        + list(shap_pre.named_transformers_["cat"].named_steps["ohe"].get_feature_names_out(FORENSIC_CAT_FEATURES))
    )

    bundle = {
        "model_version": "ASVRF-EAFRA-v1.1",
        "risk_classes": RISK_CLASSES,
        "op_features": OP_FEATURES,
        "forensic_features": FORENSIC_FEATURES,
        "quality_features": QUALITY_NUM_FEATURES,
        "prob_cols": prob_cols,
        "rf_base": rf_full,
        "xgb_base": xgb_full,
        "meta_model": b5_meta_model,
        "shap_preprocessor": shap_pre,
        "shap_xgb_model": shap_xgb,
        "shap_feature_names": meta_feature_names,
        "abstention_threshold": conf_threshold,
        "calibrated": True,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(bundle, EAFRA_BUNDLE_PATH)

    report = {
        "module": "M7/M8 — Evidence-Aware Forensic Risk Assessment (EAFRA)",
        "model_version": "ASVRF-EAFRA-v1.1",
        "risk_classes": RISK_CLASSES,
        "partitioning_protocol": "StratifiedGroupKFold(n_splits=5) by device_group_id with out-of-fold meta-features + sealed D5 independent test",
        "dataset_audits": {
            "d4_dev": dataset_quality_audit(df_dev, "device_group_id", "risk_label", ALL_EAFRA_FEATURES),
            "d5_independent": dataset_quality_audit(df_indep, "device_group_id", "risk_label", ALL_EAFRA_FEATURES),
        },
        "ablation_suite": ablation_results,
        "statistical_tests": stats_tests,
        "hypotheses_summary": {
            "H2_evidence_fusion": {
                "B2_XGB_op_only_macro_f1": ablation_results["B2_XGB_OperationalOnly"]["independent_test"]["macro_f1"],
                "B3_prob_stack_macro_f1": ablation_results["B3_ProbStackingOnly"]["independent_test"]["macro_f1"],
                "B5_full_eafra_macro_f1": ablation_results["B5_FullEAFRA_Ungated"]["independent_test"]["macro_f1"],
                "mcnemar_p_value_vs_B2": stats_tests["B5_vs_B2_XGB_OperationalOnly"]["p_value"],
            },
            "H3_evidence_gates": {
                "B5_ungated_unsupported_low_risk_rate": ablation_results["B5_FullEAFRA_Ungated"]["independent_test"]["safety"]["unsupported_low_risk_rate"],
                "B6_gated_unsupported_low_risk_rate": ablation_results["B6_FullEAFRA_Gated"]["independent_test"]["safety"]["unsupported_low_risk_rate"],
                "B6_abstention_rate": ablation_results["B6_FullEAFRA_Gated"]["independent_test"]["safety"]["abstention_rate"],
                "B6_selective_accuracy": ablation_results["B6_FullEAFRA_Gated"]["independent_test"]["selective_classification"].get("accuracy", 0.0),
            },
            "H4_calibration": {
                "raw_ece": ablation_results["B5_FullEAFRA_Ungated"]["uncalibrated_comparison"]["ece"],
                "calibrated_ece": ablation_results["B5_FullEAFRA_Ungated"]["independent_test"]["calibration"]["ece"],
                "raw_brier": ablation_results["B5_FullEAFRA_Ungated"]["uncalibrated_comparison"]["brier_score"],
                "calibrated_brier": ablation_results["B5_FullEAFRA_Ungated"]["independent_test"]["calibration"]["brier_score"],
            },
        },
        "artifact_sha256": {
            "eafra_bundle.joblib": sha256_file(EAFRA_BUNDLE_PATH),
            "d4_recovery_risk_dev.csv": sha256_file(DEV_DATASET),
            "d5_recovery_risk_independent.csv": sha256_file(INDEP_DATASET),
        },
    }

    with open(EAFRA_REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("=" * 72)
    print("EAFRA TRAINING & ABLATION SUITE (B0-B6) COMPLETE")
    for bname in ["B0_RuleBaseline", "B1_RF_OperationalOnly", "B2_XGB_OperationalOnly", "B3_ProbStackingOnly", "B4_OperationalPlusForensic", "B5_FullEAFRA_Ungated"]:
        it = ablation_results[bname]["independent_test"]
        cal = f" | ECE={it['calibration']['ece']:.4f}" if "calibration" in it else ""
        print(f"  {bname:28s} | D5 Acc={it['accuracy']*100:6.2f}% | Macro-F1={it['macro_f1']:.4f} | UnsupLow={it['safety']['unsupported_low_risk_rate']:.4f}{cal}")
    b6 = ablation_results["B6_FullEAFRA_Gated"]["independent_test"]
    print(f"  {'B6_FullEAFRA_Gated':28s} | SelAcc={b6['selective_classification']['accuracy']*100:6.2f}% | Cov={b6['safety']['coverage']*100:5.1f}% | UnsupLow={b6['safety']['unsupported_low_risk_rate']:.4f}")
    print("=" * 72)
    return report


if __name__ == "__main__":
    train_and_evaluate_eafra()
