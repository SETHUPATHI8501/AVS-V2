import json
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

DATASET_PATH = os.path.join(os.path.dirname(__file__), "dataset", "device_fingerprint_dataset.csv")
MODEL_DIR = os.path.join(os.path.dirname(__file__), "models")
MODEL_PATH = os.path.join(MODEL_DIR, "fingerprint_model.joblib")
METRICS_PATH = os.path.join(MODEL_DIR, "evaluation_metrics.json")


def train_model():
    """Trains Random Forest Classifier pipeline for adaptive device fingerprinting."""
    if not os.path.exists(DATASET_PATH):
        raise FileNotFoundError(f"Dataset file '{DATASET_PATH}' does not exist. Run generate_dataset.py first.")

    df = pd.read_csv(DATASET_PATH)

    # Feature and Target definition
    categorical_features = ["interface", "device_type", "filesystem", "manufacturer_vendor", "health_status"]
    numeric_features = ["capacity_gb", "read_only", "rota"]
    target_column = "target_category"

    X = df[categorical_features + numeric_features]
    y = df[target_column]

    # Split: 70% train, 15% validation, 15% test
    X_train, X_temp, y_train, y_temp = train_test_split(X, y, test_size=0.30, random_state=42, stratify=y)
    X_val, X_test, y_val, y_test = train_test_split(X_temp, y_temp, test_size=0.50, random_state=42, stratify=y_temp)

    # Preprocessing transformers
    numeric_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])

    categorical_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])

    preprocessor = ColumnTransformer(transformers=[
        ("num", numeric_transformer, numeric_features),
        ("cat", categorical_transformer, categorical_features),
    ])

    # Random Forest Pipeline
    model_pipeline = Pipeline(steps=[
        ("preprocessor", preprocessor),
        ("classifier", RandomForestClassifier(
            n_estimators=120,
            max_depth=12,
            min_samples_split=2,
            random_state=42,
            class_weight="balanced",
        )),
    ])

    # Fit on training set
    model_pipeline.fit(X_train, y_train)

    # Validation evaluation
    y_val_pred = model_pipeline.predict(X_val)
    val_acc = accuracy_score(y_val, y_val_pred)

    # Test set evaluation
    y_test_pred = model_pipeline.predict(X_test)
    test_acc = accuracy_score(y_test, y_test_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(y_test, y_test_pred, average="weighted")
    cm = confusion_matrix(y_test, y_test_pred, labels=np.unique(y))

    labels = list(np.unique(y))
    cm_dict = {
        labels[i]: {labels[j]: int(cm[i][j]) for j in range(len(labels))}
        for i in range(len(labels))
    }

    metrics = {
        "model_type": "RandomForestClassifier",
        "n_estimators": 120,
        "max_depth": 12,
        "train_samples": len(X_train),
        "validation_samples": len(X_val),
        "test_samples": len(X_test),
        "validation_accuracy": round(float(val_acc), 4),
        "test_accuracy": round(float(test_acc), 4),
        "precision_weighted": round(float(precision), 4),
        "recall_weighted": round(float(recall), 4),
        "f1_weighted": round(float(f1), 4),
        "confusion_matrix": cm_dict,
        "categories": labels,
    }

    # Save trained pipeline and metrics
    os.makedirs(MODEL_DIR, exist_ok=True)
    joblib.dump(model_pipeline, MODEL_PATH)

    with open(METRICS_PATH, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    print("=" * 60)
    print("ASVRF ML FINGERPRINT MODEL TRAINED SUCCESSFULLY")
    print(f"Validation Accuracy: {val_acc * 100:.2f}%")
    print(f"Test Accuracy:       {test_acc * 100:.2f}%")
    print(f"Precision (weighted): {precision:.4f}")
    print(f"Recall (weighted):    {recall:.4f}")
    print(f"F1-Score (weighted):  {f1:.4f}")
    print(f"Saved model pipeline to '{MODEL_PATH}'")
    print("=" * 60)

    return metrics


if __name__ == "__main__":
    train_model()
