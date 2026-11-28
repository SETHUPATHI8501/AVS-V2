import hashlib
import math
from typing import Any, Callable

import numpy as np
import pandas as pd
from scipy.stats import chi2
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_recall_fscore_support,
)


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_classification_metrics(y_true: np.ndarray, y_pred: np.ndarray, labels: list[str]) -> dict[str, Any]:
    acc = float(accuracy_score(y_true, y_pred))
    b_acc = float(balanced_accuracy_score(y_true, y_pred))
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="macro", zero_division=0
    )
    p_cls, r_cls, f1_cls, sup_cls = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average=None, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    cm_dict = {
        labels[i]: {labels[j]: int(cm[i][j]) for j in range(len(labels))}
        for i in range(len(labels))
    }
    per_class = {
        labels[i]: {
            "precision": round(float(p_cls[i]), 4),
            "recall": round(float(r_cls[i]), 4),
            "f1": round(float(f1_cls[i]), 4),
            "support": int(sup_cls[i]),
        }
        for i in range(len(labels))
    }
    return {
        "accuracy": round(acc, 4),
        "balanced_accuracy": round(b_acc, 4),
        "macro_precision": round(float(macro_p), 4),
        "macro_recall": round(float(macro_r), 4),
        "macro_f1": round(float(macro_f1), 4),
        "per_class": per_class,
        "confusion_matrix": cm_dict,
    }


def compute_calibration_metrics(
    y_true: np.ndarray, probs: np.ndarray, labels: list[str], n_bins: int = 10
) -> dict[str, Any]:
    label_to_idx = {lbl: idx for idx, lbl in enumerate(labels)}
    y_idx = np.array([label_to_idx[val] for val in y_true], dtype=int)
    probs_clipped = np.clip(probs, 1e-7, 1.0 - 1e-7)
    probs_clipped = probs_clipped / probs_clipped.sum(axis=1, keepdims=True)

    ll = float(log_loss(y_idx, probs_clipped, labels=list(range(len(labels)))))

    # Multiclass Brier score: mean squared error over one-hot class matrix
    one_hot = np.zeros_like(probs_clipped)
    one_hot[np.arange(len(y_idx)), y_idx] = 1.0
    brier_multi = float(np.mean(np.sum((probs_clipped - one_hot) ** 2, axis=1)))

    # Top-label Expected Calibration Error (ECE)
    confidences = probs_clipped.max(axis=1)
    pred_idx = probs_clipped.argmax(axis=1)
    accuracies = (pred_idx == y_idx).astype(float)

    bin_edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    reliability_bins = []
    n = len(y_idx)
    for b in range(n_bins):
        lo, hi = bin_edges[b], bin_edges[b + 1]
        if b == n_bins - 1:
            mask = (confidences >= lo) & (confidences <= hi)
        else:
            mask = (confidences >= lo) & (confidences < hi)
        count = int(mask.sum())
        if count > 0:
            avg_conf = float(confidences[mask].mean())
            avg_acc = float(accuracies[mask].mean())
            ece += (count / n) * abs(avg_acc - avg_conf)
            reliability_bins.append({
                "bin": f"{lo:.1f}-{hi:.1f}",
                "count": count,
                "avg_confidence": round(avg_conf, 4),
                "empirical_accuracy": round(avg_acc, 4),
            })

    return {
        "brier_score": round(brier_multi, 4),
        "log_loss": round(ll, 4),
        "ece": round(float(ece), 4),
        "reliability_bins": reliability_bins,
    }


def cluster_bootstrap_ci(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    groups: np.ndarray,
    metric_fn: Callable[[np.ndarray, np.ndarray], float],
    n_boot: int = 400,
    seed: int = 42,
) -> dict[str, float]:
    rng = np.random.default_rng(seed)
    unique_groups = np.unique(groups)
    group_indices = {g: np.where(groups == g)[0] for g in unique_groups}
    scores = []
    for _ in range(n_boot):
        sampled_groups = rng.choice(unique_groups, size=len(unique_groups), replace=True)
        idx = np.concatenate([group_indices[g] for g in sampled_groups])
        scores.append(float(metric_fn(y_true[idx], y_pred[idx])))
    lo, hi = np.percentile(scores, [2.5, 97.5])
    return {
        "point": round(float(metric_fn(y_true, y_pred)), 4),
        "ci_95_low": round(float(lo), 4),
        "ci_95_high": round(float(hi), 4),
    }


def mcnemar_test(y_true: np.ndarray, pred_a: np.ndarray, pred_b: np.ndarray) -> dict[str, Any]:
    correct_a = (pred_a == y_true)
    correct_b = (pred_b == y_true)
    b_only = int(np.sum(correct_a & ~correct_b))
    c_only = int(np.sum(~correct_a & correct_b))
    denom = b_only + c_only
    if denom == 0:
        return {"b_only_correct": b_only, "c_only_correct": c_only, "statistic": 0.0, "p_value": 1.0}
    stat = ((abs(b_only - c_only) - 1) ** 2) / denom if denom >= 1 else 0.0
    p_val = float(chi2.sf(stat, df=1))
    return {
        "b_only_correct": b_only,
        "c_only_correct": c_only,
        "statistic": round(float(stat), 4),
        "p_value": round(p_val, 6),
    }


def dataset_quality_audit(
    df: pd.DataFrame, group_col: str, label_col: str, feature_cols: list[str]
) -> dict[str, Any]:
    missing_rates = {col: round(float(df[col].isna().mean()), 4) for col in feature_cols if col in df.columns}
    unknown_rates = {
        col: round(float((df[col].astype(str).str.lower() == "unknown").mean()), 4)
        for col in feature_cols
        if col in df.columns and df[col].dtype == object
    }
    class_counts = {str(k): int(v) for k, v in df[label_col].value_counts().to_dict().items()}
    dup_features = int(df.duplicated(subset=[c for c in feature_cols if c in df.columns]).sum())
    return {
        "row_count": int(len(df)),
        "unique_groups": int(df[group_col].nunique()) if group_col in df.columns else 0,
        "class_balance": class_counts,
        "missing_rates": missing_rates,
        "unknown_value_rates": unknown_rates,
        "duplicate_feature_rows": dup_features,
    }


def predictive_entropy(probs: np.ndarray) -> np.ndarray:
    p = np.clip(probs, 1e-12, 1.0)
    return -np.sum(p * np.log2(p), axis=1)
