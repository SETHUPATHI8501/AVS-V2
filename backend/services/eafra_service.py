import json
import math
import os
from typing import Any, Dict, List

import joblib
import numpy as np
import pandas as pd
import shap

from services.fingerprint_service import parse_capacity_to_gb

EAFRA_BUNDLE_PATH = os.path.join(os.path.dirname(__file__), "..", "ml", "models", "eafra_bundle.joblib")
_eafra_bundle = None


def load_eafra_bundle():
    """Loads the trained EAFRA fusion bundle safely."""
    global _eafra_bundle
    if _eafra_bundle is not None:
        return _eafra_bundle
    if os.path.exists(EAFRA_BUNDLE_PATH):
        try:
            _eafra_bundle = joblib.load(EAFRA_BUNDLE_PATH)
            return _eafra_bundle
        except Exception as err:
            print(f"Warning: Failed to load EAFRA bundle: {err}")
    return None


def _shannon_entropy(probs: np.ndarray) -> float:
    p = np.clip(probs, 1e-12, 1.0)
    return float(-np.sum(p * np.log2(p)))


def _compute_shap_attributions(
    bundle: Dict[str, Any],
    meta_df: pd.DataFrame,
    pred_idx: int,
) -> List[Dict[str, Any]]:
    """Computes per-feature SHAP attributions grouped into Operational, Forensic, and Evidence Quality."""
    shap_pre = bundle["shap_preprocessor"]
    shap_xgb = bundle["shap_xgb_model"]
    feat_names = bundle["shap_feature_names"]

    X_trans = shap_pre.transform(meta_df)
    explainer = shap.TreeExplainer(shap_xgb)
    sv = explainer.shap_values(X_trans)

    # shap >=0.45 returns ndarray (n_samples, n_features, n_classes) or list of arrays
    if isinstance(sv, list):
        vec = np.asarray(sv[pred_idx])[0]
    else:
        arr = np.asarray(sv)
        if arr.ndim == 3:
            vec = arr[0, :, pred_idx]
        else:
            vec = arr[0]

    grouped: Dict[str, float] = {}
    for fname, val in zip(feat_names, vec):
        if fname.startswith("rf_prob_") or fname.startswith("xgb_prob_"):
            key = "operational_base_models"
        elif fname.startswith("acquisition_scope_"):
            key = "acquisition_scope"
        else:
            key = fname
        grouped[key] = grouped.get(key, 0.0) + float(val)

    def _domain(col: str) -> str:
        if col in {"operational_base_models"}:
            return "Operational"
        if col in {
            "acquisition_scope",
            "recovered_artifact_count",
            "residual_nonzero_ratio",
            "signature_hit_count",
            "metadata_remnants_found",
            "unallocated_entropy",
        }:
            return "Forensic"
        return "Evidence Quality"

    items = [
        {
            "feature": k,
            "domain": _domain(k),
            "shap_value": round(v, 4),
            "abs_impact": round(abs(v), 4),
        }
        for k, v in grouped.items()
    ]
    items.sort(key=lambda x: -x["abs_impact"])
    return items[:10]


def assess_recovery_risk_eafra(
    device_dict: Dict[str, Any],
    case_dict: Dict[str, Any],
    policy_dict: Dict[str, Any] | None,
    job_dict: Dict[str, Any] | None,
    verification_dict: Dict[str, Any] | None,
    evidence_items: List[Dict[str, Any]],
    quality_dict: Dict[str, Any],
    abstention_threshold: float = 0.60,
) -> Dict[str, Any]:
    """
    M7/M8 — Executes EAFRA hybrid fusion [P_RF(X), P_XGB(X), E, Q] + hard evidence gates G_i
    + selective abstention + SHAP attribution separation.
    """
    bundle = load_eafra_bundle()
    policy_version = policy_dict["policy_version"] if policy_dict else "UNPLANNED"

    # Build Operational X snapshot
    cap_gb = parse_capacity_to_gb(device_dict.get("capacity", "")) or 256.0
    method_str = (policy_dict or {}).get("recommended_method", "")
    method_lower = method_str.lower()
    if "nvme" in method_lower and "sanitize" in method_lower:
        san_method = "purge_nvme_sanitize"
    elif "crypto" in method_lower:
        san_method = "purge_crypto_erase"
    elif "ata" in method_lower or "security erase" in method_lower:
        san_method = "purge_ata_secure_erase"
    elif "destroy" in method_lower:
        san_method = "destroy_physical"
    elif "clear" in method_lower or "overwrite" in method_lower:
        san_method = "clear_overwrite"
    else:
        san_method = "none"

    op_row = {
        "media_type": device_dict.get("device_type", "unknown"),
        "interface": device_dict.get("interface", "unknown"),
        "capacity_gb": cap_gb,
        "device_age_months": 24,
        "encryption_status": case_dict.get("encryption_status", "none"),
        "data_sensitivity": case_dict.get("data_sensitivity", "high"),
        "disposition": case_dict.get("disposition", "external_transfer"),
        "sanitization_method": san_method,
        "policy_compatible": int(bool((policy_dict or {}).get("capability_compatible", False))),
        "execution_status": (job_dict or {}).get("execution_status", "failed"),
        "verification_outcome": (verification_dict or {}).get("outcome", "unknown"),
        "verification_coverage_pct": float((verification_dict or {}).get("coverage_pct", 0.0) or 0.0),
    }

    # Aggregate Forensic E snapshot
    if evidence_items:
        acq_scope = evidence_items[-1].get("acquisition_scope", "physical")
        rec_artifacts = sum(int(e.get("recovered_artifact_count", 0) or 0) for e in evidence_items)
        nz_ratio = max(float(e.get("residual_nonzero_ratio", 0.0) or 0.0) for e in evidence_items)
        sig_hits = 0
        for e in evidence_items:
            raw_hits = e.get("signature_hits_json")
            if isinstance(raw_hits, str) and raw_hits.strip():
                try:
                    sig_hits += len(json.loads(raw_hits))
                except Exception:
                    pass
        remnants = int(any(bool(e.get("metadata_remnants_found", False)) for e in evidence_items))
        entropy = max(float(e.get("unallocated_entropy", 0.0) or 0.0) for e in evidence_items)
    else:
        acq_scope = "targeted_sample"
        rec_artifacts = 0
        nz_ratio = 0.0
        sig_hits = 0
        remnants = 0
        entropy = 0.0

    forensic_row = {
        "acquisition_scope": acq_scope,
        "recovered_artifact_count": rec_artifacts,
        "residual_nonzero_ratio": nz_ratio,
        "signature_hit_count": sig_hits,
        "metadata_remnants_found": remnants,
        "unallocated_entropy": entropy,
    }

    quality_row = {
        "hash_valid": int(bool(quality_dict.get("hash_valid", False))),
        "provenance_complete": int(bool(quality_dict.get("provenance_complete", False))),
        "acquisition_completeness": float(quality_dict.get("acquisition_completeness", 0.0) or 0.0),
        "forensic_coverage_pct": float(quality_dict.get("coverage_pct", 0.0) or 0.0),
        "identity_consistent": int(bool(quality_dict.get("identity_consistent", False))),
        "sanitization_verified": int(bool(quality_dict.get("sanitization_verified", False))),
        "contradiction_count": len(quality_dict.get("contradiction_flags", [])),
    }

    input_snapshot = {
        "operational": op_row,
        "forensic": forensic_row,
        "quality": quality_row,
        "evidence_ids": [e.get("evidence_id") for e in evidence_items],
    }

    gate_status = quality_dict.get("hard_gate_status", "INSUFFICIENT_EVIDENCE")
    failed_gates = quality_dict.get("failed_gates", [])
    policy_reasons = [policy_dict["rationale"]] if policy_dict else ["No sanitization policy plan recorded."]
    gate_reasons = (
        [f"Failed gate {g}: {quality_dict.get('limitations', '')}" for g in failed_gates]
        if failed_gates
        else ["All evidence quality hard gates passed."]
    )

    if bundle is None:
        return {
            "model_version": "ASVRF-EAFRA-UNAVAILABLE",
            "policy_version": policy_version,
            "input_snapshot_json": json.dumps(input_snapshot),
            "class_probabilities_json": json.dumps({}),
            "predicted_risk_class": None,
            "decision_state": "INSUFFICIENT_EVIDENCE" if gate_status != "GATES_PASSED" else "REVIEW_REQUIRED",
            "confidence": 0.0,
            "predictive_entropy": 0.0,
            "uncertainty_flag": True,
            "abstained": True,
            "abstention_reason": "EAFRA ML bundle unavailable; refusing to substitute an unsupported risk decision.",
            "operational_summary_json": json.dumps(op_row),
            "forensic_summary_json": json.dumps(forensic_row),
            "quality_summary_json": json.dumps(quality_row),
            "shap_attributions_json": json.dumps([]),
            "policy_reasons_json": json.dumps(policy_reasons),
            "gate_reasons_json": json.dumps(gate_reasons),
            "recommended_next_action": "Train/load EAFRA model bundle and review case evidence.",
        }

    risk_classes: List[str] = bundle["risk_classes"]
    op_df = pd.DataFrame([op_row])
    p_rf = bundle["rf_base"].predict_proba(op_df)
    p_xgb = bundle["xgb_base"].predict_proba(op_df)

    meta_dict: Dict[str, Any] = {}
    for idx, cls_name in enumerate(risk_classes):
        meta_dict[f"rf_prob_{cls_name}"] = float(p_rf[0, idx])
        meta_dict[f"xgb_prob_{cls_name}"] = float(p_xgb[0, idx])
    meta_dict.update(forensic_row)
    meta_dict.update(quality_row)
    meta_df = pd.DataFrame([meta_dict])

    probs = bundle["meta_model"].predict_proba(meta_df)[0]
    max_idx = int(probs.argmax())
    raw_pred_class = risk_classes[max_idx]
    confidence = round(float(probs[max_idx]), 4)
    ent = round(_shannon_entropy(probs), 4)
    probs_map = {cls_name: round(float(p), 4) for cls_name, p in zip(risk_classes, probs)}

    try:
        shap_attrs = _compute_shap_attributions(bundle, meta_df, max_idx)
    except Exception:
        shap_attrs = []

    # Hard Gate + Selective Prediction Abstention Logic (Core Contribution C4)
    abstained = False
    abstention_reason = None
    decision_state = "RISK_ESTIMATED"
    predicted_class: str | None = raw_pred_class
    uncertainty_flag = confidence < abstention_threshold

    if gate_status != "GATES_PASSED":
        abstained = True
        predicted_class = None
        decision_state = gate_status
        uncertainty_flag = True
        abstention_reason = (
            f"Hard evidence-quality gate triggered ({gate_status}: {', '.join(failed_gates)}). "
            f"Abstaining rather than issuing an unsupported risk class (raw candidate was {raw_pred_class} at {confidence*100:.1f}%)."
        )
    elif confidence < abstention_threshold:
        abstained = True
        predicted_class = None
        decision_state = "REVIEW_REQUIRED"
        abstention_reason = (
            f"Selective prediction abstention: calibrated confidence ({confidence*100:.1f}%) "
            f"is below threshold ({abstention_threshold*100:.0f}%)."
        )

    if decision_state == "INSUFFICIENT_EVIDENCE":
        next_action = "Re-acquire valid forensic evidence with verified SHA-256 hash, full provenance, and >=60% coverage."
    elif decision_state == "SANITIZATION_NOT_VERIFIED":
        next_action = "Complete approved sanitization execution and run verification procedure before risk certification."
    elif decision_state == "REVIEW_REQUIRED":
        next_action = "Escalate to senior forensic reviewer to resolve contradictions, identity mismatch, or low confidence."
    elif predicted_class in ("HIGH", "CRITICAL"):
        next_action = "Quarantine target media immediately and execute NIST SP 800-88 Rev. 2 Purge or Physical Destruction."
    elif predicted_class == "MEDIUM":
        next_action = "Review residual artifacts/metadata remnants and perform targeted re-sanitization before transfer."
    else:
        next_action = "Eligible for evidence-linked platform certificate issuance subject to organizational retention policy."

    return {
        "model_version": bundle["model_version"],
        "policy_version": policy_version,
        "input_snapshot_json": json.dumps(input_snapshot),
        "class_probabilities_json": json.dumps(probs_map),
        "predicted_risk_class": predicted_class,
        "decision_state": decision_state,
        "confidence": confidence,
        "predictive_entropy": ent,
        "uncertainty_flag": uncertainty_flag,
        "abstained": abstained,
        "abstention_reason": abstention_reason,
        "operational_summary_json": json.dumps({
            **op_row,
            "rf_probs": {c: round(float(p_rf[0, i]), 4) for i, c in enumerate(risk_classes)},
            "xgb_probs": {c: round(float(p_xgb[0, i]), 4) for i, c in enumerate(risk_classes)},
        }),
        "forensic_summary_json": json.dumps(forensic_row),
        "quality_summary_json": json.dumps(quality_row),
        "shap_attributions_json": json.dumps(shap_attrs),
        "policy_reasons_json": json.dumps(policy_reasons),
        "gate_reasons_json": json.dumps(gate_reasons),
        "recommended_next_action": next_action,
    }
