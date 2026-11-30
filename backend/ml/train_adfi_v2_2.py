
import json
import os
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd

from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    ExtraTreesClassifier,
    RandomForestClassifier,
    VotingClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.metrics import f1_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import (
    LabelEncoder,
    OneHotEncoder,
    StandardScaler,
)

from xgboost import XGBClassifier

from eval_utils import (
    cluster_bootstrap_ci,
    compute_calibration_metrics,
    compute_classification_metrics,
    dataset_quality_audit,
    mcnemar_test,
    sha256_file,
)


# ============================================================
# 1. PATHS AND CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEV_DATASET = os.path.join(
    BASE_DIR, "datasets", "d1_adfi_dev.csv"
)

INDEP_DATASET = os.path.join(
    BASE_DIR, "datasets", "d5_adfi_independent.csv"
)

MODEL_DIR = os.path.join(BASE_DIR, "models")
REPORT_DIR = os.path.join(BASE_DIR, "reports")

ADFI_MODEL_PATH = os.path.join(
    MODEL_DIR, "adfi_v2_2_model.joblib"
)

ADFI_REPORT_PATH = os.path.join(
    REPORT_DIR, "adfi_v2_2_evaluation_report.json"
)

MODEL_VERSION = "ASVRF-ADFI-v2.2"

OUTER_FOLDS = 5
INNER_FOLDS = 3

# Outer CV uses shuffle=False, so no random state applies.
OUTER_RANDOM_STATE = None

INNER_RANDOM_STATE_BASE = 100
FINAL_INNER_RANDOM_STATE = 2026

CATEGORICAL_FEATURES = [
    "interface",
    "device_type",
    "filesystem",
    "manufacturer_vendor",
    "health_status",
]

NUMERIC_FEATURES = [
    "capacity_gb",
    "read_only",
    "rota",
    "power_on_hours",
    "wear_level_pct",
    "smart_supported",
    "removable_flag",
]

ALL_FEATURES = (
    CATEGORICAL_FEATURES + NUMERIC_FEATURES
)

REQUIRED_COLUMNS = [
    *ALL_FEATURES,
    "target_category",
    "device_group_id",
    "session_group_id",
    "record_id",
    "is_simulated",
]


# ============================================================
# 2. RULE BASELINE
# ============================================================

def rule_baseline_predict(df: pd.DataFrame) -> np.ndarray:

    predictions = []

    for _, row in df.iterrows():

        iface = str(row.get("interface", "")).lower()
        dtype = str(row.get("device_type", "")).lower()

        rota = row.get("rota", -1)
        cap = float(row.get("capacity_gb", 0) or 0)
        rem = int(row.get("removable_flag", 0) or 0)

        if "nvme" in iface or "nvme" in dtype:

            predictions.append(
                "NVMe Solid-State Storage"
            )

        elif (
            "usb" in iface
            or "usb" in dtype
            or rem == 1
        ):

            predictions.append(
                "USB Removable Flash Storage"
            )

        elif "hdd" in dtype or rota == 1:

            predictions.append(
                "Mechanical Hard Disk Drive"
            )

        elif (
            "ssd" in dtype
            or ("sata" in iface and rota == 0)
        ):

            predictions.append(
                "SATA Solid-State Drive"
            )

        elif cap > 0 and iface == "sata":

            predictions.append(
                "SATA Solid-State Drive"
            )

        else:

            predictions.append(
                "Legacy / Unknown Storage Device"
            )

    return np.asarray(predictions)


# ============================================================
# 3. PREPROCESSING
# ============================================================

def build_preprocessor() -> ColumnTransformer:

    numeric_transformer = Pipeline(
        steps=[
            (
                "imputer",
                SimpleImputer(strategy="median"),
            ),
            (
                "scaler",
                StandardScaler(),
            ),
        ]
    )

    categorical_transformer = Pipeline(
        steps=[
            (
                "imputer",
                SimpleImputer(
                    strategy="constant",
                    fill_value="unknown",
                ),
            ),
            (
                "onehot",
                OneHotEncoder(
                    handle_unknown="ignore",
                    sparse_output=False,
                ),
            ),
        ]
    )

    return ColumnTransformer(
        transformers=[
            (
                "num",
                numeric_transformer,
                NUMERIC_FEATURES,
            ),
            (
                "cat",
                categorical_transformer,
                CATEGORICAL_FEATURES,
            ),
        ]
    )


# ============================================================
# 4. DATASET VALIDATION
# ============================================================

def validate_single_dataset(df, name):

    missing = sorted(
        set(REQUIRED_COLUMNS) - set(df.columns)
    )

    if missing:
        raise ValueError(
            f"{name} missing columns: {missing}"
        )

    if df.empty:
        raise ValueError(
            f"{name} dataset is empty."
        )

    required_group_columns = [
        "device_group_id",
        "session_group_id",
        "record_id",
        "target_category",
    ]

    for column in required_group_columns:

        if df[column].isna().any():

            raise ValueError(
                f"{name} has missing values in {column}."
            )

    if df["record_id"].duplicated().any():

        raise ValueError(
            f"{name} has duplicate record IDs."
        )

    # Both evaluation cohorts must be explicitly synthetic.
    simulated_values = (
        df["is_simulated"]
        .astype(str)
        .str.strip()
        .str.lower()
    )

    if not simulated_values.isin(
        ["true", "1"]
    ).all():

        raise ValueError(
            f"{name} contains records not marked synthetic."
        )

    # Every device group must have one target label.
    mixed_device_labels = (
        df.groupby("device_group_id")[
            "target_category"
        ].nunique().gt(1)
    )

    if mixed_device_labels.any():

        raise ValueError(
            f"{name} contains device groups with mixed labels."
        )

    # A session must not belong to multiple devices.
    session_device_counts = (
        df.groupby("session_group_id")[
            "device_group_id"
        ].nunique()
    )

    if session_device_counts.gt(1).any():

        raise ValueError(
            f"{name} contains sessions spanning multiple devices."
        )

    # A session must also have a consistent target label.
    session_label_counts = (
        df.groupby("session_group_id")[
            "target_category"
        ].nunique()
    )

    if session_label_counts.gt(1).any():

        raise ValueError(
            f"{name} contains sessions with mixed target labels."
        )


def load_and_validate_datasets():

    df_dev = pd.read_csv(DEV_DATASET)
    df_indep = pd.read_csv(INDEP_DATASET)

    validate_single_dataset(
        df_dev,
        "D1 development",
    )

    validate_single_dataset(
        df_indep,
        "D5 independent",
    )

    overlap_devices = (
        set(df_dev["device_group_id"])
        & set(df_indep["device_group_id"])
    )

    overlap_sessions = (
        set(df_dev["session_group_id"])
        & set(df_indep["session_group_id"])
    )

    overlap_records = (
        set(df_dev["record_id"])
        & set(df_indep["record_id"])
    )

    if overlap_devices:
        raise ValueError(
            "D1/D5 device-group overlap detected."
        )

    if overlap_sessions:
        raise ValueError(
            "D1/D5 session-group overlap detected."
        )

    if overlap_records:
        raise ValueError(
            "D1/D5 record-ID overlap detected."
        )

    if set(df_dev["target_category"]) != set(
        df_indep["target_category"]
    ):

        raise ValueError(
            "D1 and D5 target classes do not match."
        )

    return df_dev, df_indep


# ============================================================
# 5. MODEL CANDIDATES
# ============================================================

def make_base_model_factories():

    return {

        "RandomForest": lambda: RandomForestClassifier(
            n_estimators=300,
            max_depth=18,
            min_samples_split=2,
            min_samples_leaf=1,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        ),

        "ExtraTrees": lambda: ExtraTreesClassifier(
            n_estimators=300,
            max_depth=20,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        ),

        "XGBoost": lambda: XGBClassifier(
            n_estimators=300,
            max_depth=8,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_alpha=0.1,
            reg_lambda=1.5,
            objective="multi:softprob",
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=-1,
        ),

        "CalibratedEnsemble": lambda: VotingClassifier(
            estimators=[
                (
                    "rf",
                    RandomForestClassifier(
                        n_estimators=250,
                        max_depth=18,
                        class_weight="balanced",
                        random_state=42,
                        n_jobs=-1,
                    ),
                ),
                (
                    "et",
                    ExtraTreesClassifier(
                        n_estimators=250,
                        max_depth=20,
                        class_weight="balanced",
                        random_state=42,
                        n_jobs=-1,
                    ),
                ),
                (
                    "xgb",
                    XGBClassifier(
                        n_estimators=250,
                        max_depth=8,
                        learning_rate=0.05,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        reg_alpha=0.1,
                        reg_lambda=1.5,
                        objective="multi:softprob",
                        eval_metric="mlogloss",
                        random_state=42,
                        n_jobs=-1,
                    ),
                ),
            ],
            voting="soft",
            weights=[1.0, 1.0, 1.5],
            n_jobs=1,
        ),
    }


# ============================================================
# 6. GROUP-AWARE INNER CALIBRATION SPLITS
# ============================================================

def create_inner_group_splits(
    X,
    y,
    groups,
    random_state,
):

    splitter = StratifiedGroupKFold(
        n_splits=INNER_FOLDS,
        shuffle=True,
        random_state=random_state,
    )

    splits = list(
        splitter.split(X, y, groups)
    )

    validation_counts = np.zeros(
        len(X),
        dtype=int,
    )

    split_audit = []

    all_classes = set(np.unique(y))

    for fold_number, (train_idx, valid_idx) in enumerate(
        splits,
        start=1,
    ):

        train_groups = set(groups[train_idx])
        valid_groups = set(groups[valid_idx])

        overlap = train_groups & valid_groups

        if overlap:

            raise AssertionError(
                f"Inner fold {fold_number}: group overlap."
            )

        train_classes = set(
            np.unique(y[train_idx])
        )

        valid_classes = set(
            np.unique(y[valid_idx])
        )

        if train_classes != all_classes:

            raise AssertionError(
                f"Inner fold {fold_number}: "
                "training classes are incomplete."
            )

        if valid_classes != all_classes:

            raise AssertionError(
                f"Inner fold {fold_number}: "
                "validation classes are incomplete."
            )

        validation_counts[valid_idx] += 1

        split_audit.append(
            {
                "fold": fold_number,
                "train_rows": int(len(train_idx)),
                "validation_rows": int(len(valid_idx)),
                "train_groups": int(len(train_groups)),
                "validation_groups": int(len(valid_groups)),
                "group_overlap": int(len(overlap)),
                "train_classes": int(len(train_classes)),
                "validation_classes": int(len(valid_classes)),
            }
        )

    if not np.all(validation_counts == 1):

        raise AssertionError(
            "Inner validation folds do not partition "
            "training observations exactly once."
        )

    return splits, split_audit


# ============================================================
# 7. GROUP-AWARE CALIBRATED MODEL
# ============================================================

def make_calibrated_model(
    base_estimator,
    X_train,
    y_train,
    groups_train,
    random_state,
):

    inner_splits, inner_audit = create_inner_group_splits(
        X_train,
        y_train,
        groups_train,
        random_state,
    )

    estimator_pipeline = Pipeline(
        steps=[
            (
                "preprocessor",
                build_preprocessor(),
            ),
            (
                "classifier",
                base_estimator,
            ),
        ]
    )

    calibrated_model = CalibratedClassifierCV(
        estimator=estimator_pipeline,
        method="sigmoid",
        cv=inner_splits,
        ensemble=True,
        n_jobs=1,
    )

    return calibrated_model, inner_audit


# ============================================================
# 8. FEATURE IMPORTANCE
# ============================================================

def _map_transformed_importances(
    preprocessor,
    raw_importances,
    totals,
):

    transformed_names = list(
        preprocessor.get_feature_names_out()
    )

    if len(transformed_names) != len(raw_importances):
        return

    for transformed_name, importance in zip(
        transformed_names,
        raw_importances,
    ):

        name = str(transformed_name)

        for original_feature in ALL_FEATURES:

            if name == f"num__{original_feature}":

                totals[original_feature] += float(
                    importance
                )

                break

            if name.startswith(
                f"cat__{original_feature}_"
            ):

                totals[original_feature] += float(
                    importance
                )

                break


def extract_feature_importance(calibrated_model):

    totals = {
        feature: 0.0
        for feature in ALL_FEATURES
    }

    estimators_found = 0

    for calibrated_fold in (
        calibrated_model.calibrated_classifiers_
    ):

        fitted_pipeline = calibrated_fold.estimator

        preprocessor = fitted_pipeline.named_steps[
            "preprocessor"
        ]

        classifier = fitted_pipeline.named_steps[
            "classifier"
        ]

        if isinstance(classifier, VotingClassifier):

            base_estimators = classifier.estimators_

        else:

            base_estimators = [classifier]

        for estimator in base_estimators:

            if not hasattr(
                estimator,
                "feature_importances_",
            ):

                continue

            _map_transformed_importances(
                preprocessor,
                estimator.feature_importances_,
                totals,
            )

            estimators_found += 1

    total_importance = sum(totals.values())

    if estimators_found == 0 or total_importance <= 0:

        return {}

    return {
        feature: round(value / total_importance, 6)
        for feature, value in sorted(
            totals.items(),
            key=lambda item: item[1],
            reverse=True,
        )
    }


# ============================================================
# 9. JSON SERIALIZATION
# ============================================================

def json_safe(value):

    if isinstance(value, dict):

        return {
            str(key): json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):

        return [
            json_safe(item)
            for item in value
        ]

    if isinstance(value, np.ndarray):
        return value.tolist()

    if isinstance(value, np.integer):
        return int(value)

    if isinstance(value, np.floating):
        return float(value)

    if isinstance(value, np.bool_):
        return bool(value)

    if isinstance(value, np.str_):
        return str(value)

    return value


# ============================================================
# 10. TRAINING AND EVALUATION
# ============================================================

def train_and_evaluate_adfi_v2_2():

    print("=" * 72)
    print("ASVRF ADFI v2.2 — GROUP-AWARE CALIBRATION")
    print("=" * 72)

    # --------------------------------------------------------
    # Prevent accidental overwriting
    # --------------------------------------------------------

    existing_outputs = [
        path
        for path in [
            ADFI_MODEL_PATH,
            ADFI_REPORT_PATH,
        ]
        if os.path.exists(path)
    ]

    if existing_outputs:

        raise FileExistsError(
            "Refusing to overwrite existing v2.2 outputs: "
            + ", ".join(existing_outputs)
        )

    # --------------------------------------------------------
    # Load datasets
    # --------------------------------------------------------

    df_dev, df_indep = load_and_validate_datasets()

    le = LabelEncoder()

    y_dev_enc = le.fit_transform(
        df_dev["target_category"]
    )

    labels = list(le.classes_)

    X_dev = df_dev[ALL_FEATURES].copy()
    X_indep = df_indep[ALL_FEATURES].copy()

    y_dev = df_dev["target_category"].values
    y_indep = df_indep["target_category"].values

    groups_dev = df_dev["device_group_id"].values
    groups_indep = df_indep["device_group_id"].values

    # --------------------------------------------------------
    # Outer grouped cross-validation
    # --------------------------------------------------------

    outer_cv = StratifiedGroupKFold(
        n_splits=OUTER_FOLDS,
        shuffle=False,
        random_state=OUTER_RANDOM_STATE,
    )

    outer_splits = list(
        outer_cv.split(
            X_dev,
            y_dev_enc,
            groups_dev,
        )
    )

    outer_validation_counts = np.zeros(
        len(X_dev),
        dtype=int,
    )

    outer_fold_audit = []

    for fold_number, (train_idx, valid_idx) in enumerate(
        outer_splits,
        start=1,
    ):

        train_groups = set(
            groups_dev[train_idx]
        )

        valid_groups = set(
            groups_dev[valid_idx]
        )

        overlap = train_groups & valid_groups

        if overlap:

            raise AssertionError(
                "Outer grouped cross-validation leakage detected."
            )

        outer_validation_counts[valid_idx] += 1

        outer_fold_audit.append(
            {
                "fold": fold_number,
                "train_rows": int(len(train_idx)),
                "validation_rows": int(len(valid_idx)),
                "train_groups": int(len(train_groups)),
                "validation_groups": int(len(valid_groups)),
                "group_overlap": int(len(overlap)),
            }
        )

    if not np.all(outer_validation_counts == 1):

        raise AssertionError(
            "Outer validation folds do not partition D1 exactly once."
        )

    # --------------------------------------------------------
    # Rule baseline
    # --------------------------------------------------------

    rule_dev_pred = rule_baseline_predict(X_dev)

    rule_indep_pred = rule_baseline_predict(
        X_indep
    )

    cv_results = {
        "RuleBaseline": compute_classification_metrics(
            y_dev,
            rule_dev_pred,
            labels,
        )
    }

    indep_results = {
        "RuleBaseline": {
            **compute_classification_metrics(
                y_indep,
                rule_indep_pred,
                labels,
            ),
            "macro_f1_ci95": cluster_bootstrap_ci(
                y_indep,
                rule_indep_pred,
                groups_indep,
                lambda yt, yp: f1_score(
                    yt,
                    yp,
                    labels=labels,
                    average="macro",
                    zero_division=0,
                ),
            ),
        }
    }

    indep_preds_map = {
        "RuleBaseline": rule_indep_pred
    }

    trained_models = {}

    nested_split_audit = []

    final_fit_inner_audits = {}

    base_factories = make_base_model_factories()

    # --------------------------------------------------------
    # Train candidate models
    # --------------------------------------------------------

    for model_name, factory in base_factories.items():

        print(
            f"\nTraining candidate: {model_name}"
        )

        oof_probs = np.zeros(
            (len(X_dev), len(labels)),
            dtype=float,
        )

        for fold_number, (
            train_idx,
            valid_idx,
        ) in enumerate(
            outer_splits,
            start=1,
        ):

            X_train = X_dev.iloc[train_idx]

            y_train = y_dev_enc[train_idx]

            groups_train = groups_dev[train_idx]

            X_valid = X_dev.iloc[valid_idx]

            calibrated_model, inner_audit = (
                make_calibrated_model(
                    base_estimator=factory(),
                    X_train=X_train,
                    y_train=y_train,
                    groups_train=groups_train,
                    random_state=(
                        INNER_RANDOM_STATE_BASE
                        + fold_number
                    ),
                )
            )

            calibrated_model.fit(
                X_train,
                y_train,
            )

            fold_probs = calibrated_model.predict_proba(
                X_valid
            )

            if fold_probs.shape != (
                len(valid_idx),
                len(labels),
            ):

                raise AssertionError(
                    f"{model_name}, outer fold "
                    f"{fold_number}: invalid probability shape."
                )

            oof_probs[valid_idx] = fold_probs

            nested_split_audit.append(
                {
                    "model": model_name,
                    "outer_fold": fold_number,
                    "outer_train_rows": int(
                        len(train_idx)
                    ),
                    "outer_validation_rows": int(
                        len(valid_idx)
                    ),
                    "outer_train_groups": int(
                        len(set(groups_train))
                    ),
                    "outer_validation_groups": int(
                        len(set(groups_dev[valid_idx]))
                    ),
                    "inner_calibration_splits": inner_audit,
                }
            )

            print(
                f"  Outer fold "
                f"{fold_number}/{OUTER_FOLDS} complete"
            )

        # ----------------------------------------------------
        # Grouped OOF metrics
        # ----------------------------------------------------

        oof_pred_indices = oof_probs.argmax(
            axis=1
        )

        oof_pred = np.asarray(
            [
                labels[index]
                for index in oof_pred_indices
            ]
        )

        cv_cls = compute_classification_metrics(
            y_dev,
            oof_pred,
            labels,
        )

        cv_cal = compute_calibration_metrics(
            y_dev,
            oof_probs,
            labels,
        )

        cv_results[model_name] = {
            **cv_cls,
            "calibration": cv_cal,
        }

        # ----------------------------------------------------
        # Final model: group-aware calibration on all D1
        # ----------------------------------------------------

        final_model, final_inner_audit = (
            make_calibrated_model(
                base_estimator=factory(),
                X_train=X_dev,
                y_train=y_dev_enc,
                groups_train=groups_dev,
                random_state=FINAL_INNER_RANDOM_STATE,
            )
        )

        final_model.fit(
            X_dev,
            y_dev_enc,
        )

        # Preserve the final calibration audit.
        final_fit_inner_audits[model_name] = (
            final_inner_audit
        )

        trained_models[model_name] = final_model

        # ----------------------------------------------------
        # Independent D5 evaluation
        # ----------------------------------------------------

        indep_probs = final_model.predict_proba(
            X_indep
        )

        indep_pred_indices = indep_probs.argmax(
            axis=1
        )

        indep_pred = np.asarray(
            [
                labels[index]
                for index in indep_pred_indices
            ]
        )

        indep_preds_map[model_name] = indep_pred

        indep_cls = compute_classification_metrics(
            y_indep,
            indep_pred,
            labels,
        )

        indep_cal = compute_calibration_metrics(
            y_indep,
            indep_probs,
            labels,
        )

        indep_ci = cluster_bootstrap_ci(
            y_indep,
            indep_pred,
            groups_indep,
            lambda yt, yp: f1_score(
                yt,
                yp,
                labels=labels,
                average="macro",
                zero_division=0,
            ),
        )

        unknown_metrics = indep_cls[
            "per_class"
        ].get(
            "Legacy / Unknown Storage Device",
            {},
        )

        indep_results[model_name] = {
            **indep_cls,
            "calibration": indep_cal,
            "macro_f1_ci95": indep_ci,
            "unknown_device_detection_recall": (
                unknown_metrics.get("recall")
            ),
        }

        print(
            f"  D5 accuracy: "
            f"{indep_cls['accuracy']:.4f} | "
            f"Macro-F1: {indep_cls['macro_f1']:.4f}"
        )

    # --------------------------------------------------------
    # Model selection using D1 grouped OOF only
    # --------------------------------------------------------

    ml_candidates = list(
        base_factories.keys()
    )

    best_name = max(
        ml_candidates,
        key=lambda name: (
            cv_results[name]["macro_f1"],
            -cv_results[name]["calibration"]["ece"],
        ),
    )

    best_model = trained_models[best_name]

    feature_importance = extract_feature_importance(
        best_model
    )

    # --------------------------------------------------------
    # Paired statistical comparison on D5
    # --------------------------------------------------------

    mcnemar_vs_rule = mcnemar_test(
        y_indep,
        indep_preds_map[best_name],
        indep_preds_map["RuleBaseline"],
    )

    # --------------------------------------------------------
    # Dataset and artifact provenance
    # --------------------------------------------------------

    d1_hash = sha256_file(
        DEV_DATASET
    )

    d5_hash = sha256_file(
        INDEP_DATASET
    )

    os.makedirs(
        MODEL_DIR,
        exist_ok=True,
    )

    os.makedirs(
        REPORT_DIR,
        exist_ok=True,
    )

    bundle = {
        "model_version": MODEL_VERSION,
        "selected_model_name": best_name,
        "pipeline": best_model,
        "label_encoder_classes": labels,
        "categorical_features": CATEGORICAL_FEATURES,
        "numeric_features": NUMERIC_FEATURES,
        "feature_importance": feature_importance,
        "calibrated": True,
        "calibration_method": "sigmoid",
        "calibration_protocol": (
            "Three-fold StratifiedGroupKFold "
            "by device_group_id"
        ),
        "preprocessing_inside_calibration_estimator": True,
        "final_fit_inner_audit": (
            final_fit_inner_audits[best_name]
        ),
        "dataset_sha256": {
            "d1_adfi_dev": d1_hash,
            "d5_adfi_independent": d5_hash,
        },
        "trained_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }

    # --------------------------------------------------------
    # Save only the new v2.2 model
    # --------------------------------------------------------

    joblib.dump(
        bundle,
        ADFI_MODEL_PATH,
    )

    model_hash = sha256_file(
        ADFI_MODEL_PATH
    )

    # --------------------------------------------------------
    # Evaluation report
    # --------------------------------------------------------

    report = {

        "module": (
            "M2 — Adaptive Device Fingerprinting Intelligence"
        ),

        "model_version": MODEL_VERSION,

        "selected_model": best_name,

        "calibrated": True,

        "partitioning_protocol": {

            "outer": (
                "StratifiedGroupKFold, 5 folds, "
                "grouped by device_group_id"
            ),

            "inner": (
                "StratifiedGroupKFold, 3 folds, "
                "grouped by device_group_id"
            ),

            "outer_shuffle": False,

            # Correctly recorded as null.
            "outer_random_state": OUTER_RANDOM_STATE,

            "inner_random_state_base": (
                INNER_RANDOM_STATE_BASE
            ),

            "final_inner_random_state": (
                FINAL_INNER_RANDOM_STATE
            ),

            "d5_role": (
                "Independent synthetic evaluation cohort; "
                "not used for model selection"
            ),
        },

        "calibration_protocol": {

            "method": "sigmoid",

            "ensemble": True,

            "preprocessing_inside_calibration_estimator": True,

            "inner_group_overlap_allowed": False,

            "inner_validation_partition_required": True,

            "ensemble_training_note": (
                "With ensemble=True, each calibrated estimator "
                "is fitted on its inner training partition and "
                "calibrated on its corresponding validation "
                "partition. The final model is an ensemble of "
                "these fitted estimators, not a single estimator "
                "trained on all D1 rows."
            ),
        },

        "dataset_audits": {

            "d1_dev": dataset_quality_audit(
                df_dev,
                "device_group_id",
                "target_category",
                ALL_FEATURES,
            ),

            "d5_independent": dataset_quality_audit(
                df_indep,
                "device_group_id",
                "target_category",
                ALL_FEATURES,
            ),
        },

        "split_audits": {

            "outer_fold_count": len(
                outer_splits
            ),

            "outer_validation_each_sample_once": bool(
                np.all(
                    outer_validation_counts == 1
                )
            ),

            "outer_fold_audit": outer_fold_audit,

            "nested_group_split_audit": (
                nested_split_audit
            ),

            # Newly preserved final-fit audits.
            "final_fit_inner_audits": (
                final_fit_inner_audits
            ),
        },

        "grouped_cv_comparison": cv_results,

        "independent_test_comparison": indep_results,

        "statistical_tests": {

            f"{best_name}_vs_RuleBaseline_mcnemar": (
                mcnemar_vs_rule
            ),

        },

        "feature_importance": feature_importance,

        "artifact_sha256": {

            "adfi_v2_2_model.joblib": model_hash,

            "d1_adfi_dev.csv": d1_hash,

            "d5_adfi_independent.csv": d5_hash,

        },

        "limitations": [

            "D1 and D5 are synthetic datasets.",

            "Independent synthetic evaluation does not establish "
            "generalization to real physical storage devices.",

            "Group-aware calibration reduces device-group leakage "
            "within calibration folds but does not establish "
            "real-world validity.",

            "Feature importance is descriptive and not causal evidence.",

            "D5 results are reported for candidate comparison; "
            "model selection is performed using D1 grouped OOF metrics.",

            "With ensemble=True, final calibrated estimators are "
            "trained on inner training partitions rather than "
            "one estimator trained on the entire D1 dataset.",

        ],

        "trained_at": datetime.now(
            timezone.utc
        ).isoformat(),

    }

    # --------------------------------------------------------
    # Save report
    # --------------------------------------------------------

    with open(
        ADFI_REPORT_PATH,
        "w",
        encoding="utf-8",
    ) as report_file:

        json.dump(
            json_safe(report),
            report_file,
            indent=2,
            allow_nan=False,
        )

    # --------------------------------------------------------
    # Final console summary
    # --------------------------------------------------------

    print("\n" + "=" * 72)

    print(
        f"ADFI V2.2 COMPLETE | Selected model: {best_name}"
    )

    print("=" * 72)

    for model_name in (
        ["RuleBaseline"] + ml_candidates
    ):

        result = indep_results[model_name]

        calibration = result.get(
            "calibration"
        )

        ece_text = (
            f" | ECE={calibration['ece']:.4f}"
            if calibration is not None
            else ""
        )

        print(
            f"{model_name:20s} | "
            f"D5 Acc={result['accuracy'] * 100:6.2f}% | "
            f"Macro-F1={result['macro_f1']:.4f}"
            f"{ece_text}"
        )

    print("=" * 72)

    print(
        f"Model:  {ADFI_MODEL_PATH}"
    )

    print(
        f"Report: {ADFI_REPORT_PATH}"
    )

    return report


if __name__ == "__main__":

    train_and_evaluate_adfi_v2_2()
