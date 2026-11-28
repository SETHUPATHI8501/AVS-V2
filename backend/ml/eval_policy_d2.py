import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services.policy_engine import POLICY_VERSION, evaluate_sanitization_policy

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
D2_PATH = os.path.join(BASE_DIR, "datasets", "d2_policy_scenarios.csv")
OUT_PATH = os.path.join(BASE_DIR, "reports", "policy_evaluation_report.json")


def evaluate_policy_d2() -> dict:
    df = pd.read_csv(D2_PATH)
    aware_correct = 0
    baseline_correct = 0
    aware_compat_ok = 0
    baseline_compat_ok = 0
    unsafe_baseline = 0
    unsafe_aware = 0

    for _, row in df.iterrows():
        caps = {
            "supports_crypto_erase": bool(row["supports_crypto_erase"]),
            "supports_nvme_sanitize": bool(row["supports_nvme_sanitize"]),
            "supports_ata_secure_erase": bool(row["supports_ata_secure_erase"]),
            "supports_overwrite": bool(row["supports_overwrite"]),
            "write_blocked": bool(row["write_blocked"]),
            "smart_failed": bool(row["smart_failed"]),
            "wear_leveling_present": row["media_type"] in ("NVMe SSD", "SATA SSD", "USB flash drive"),
        }
        dev_dict = {
            "device_type": row["media_type"],
            "interface": row["interface"],
            "read_only": bool(row["write_blocked"]),
            "health_info": "WARNING (Reallocated Sectors)" if row["smart_failed"] else "PASSED",
            "capabilities_json": json.dumps(caps),
        }
        plan = evaluate_sanitization_policy(
            device_dict=dev_dict,
            data_sensitivity=row["data_sensitivity"],
            disposition=row["disposition"],
            encryption_status=row["encryption_status"],
        )
        if plan["recommended_action"] == row["expected_action"]:
            aware_correct += 1
        if plan["baseline_action"] == row["expected_action"]:
            baseline_correct += 1

        if int(plan["capability_compatible"]) == int(row["expected_capability_compatible"]):
            aware_compat_ok += 1
        if int(plan["baseline_compatible"]) == int(row["expected_capability_compatible"]):
            baseline_compat_ok += 1

        # Unsafe recommendation: recommending Purge/Clear when target is write-blocked, unknown, or flash without Purge capability
        if plan["recommended_action"] in ("Clear", "Purge") and not plan["capability_compatible"]:
            unsafe_aware += 1
        if plan["baseline_action"] in ("Clear", "Purge") and not plan["baseline_compatible"]:
            unsafe_baseline += 1

    n = len(df)
    report = {
        "module": "M3 — Sanitization Policy Engine (NIST SP 800-88 Rev. 2)",
        "policy_version": POLICY_VERSION,
        "scenario_count": n,
        "device_aware_planner": {
            "policy_agreement_rate": round(aware_correct / n, 4),
            "capability_compatibility_agreement": round(aware_compat_ok / n, 4),
            "unsafe_recommendation_rate": round(unsafe_aware / n, 4),
        },
        "device_independent_baseline": {
            "policy_agreement_rate": round(baseline_correct / n, 4),
            "capability_compatibility_agreement": round(baseline_compat_ok / n, 4),
            "unsafe_recommendation_rate": round(unsafe_baseline / n, 4),
        },
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("D2 Policy Evaluation Complete:", json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    evaluate_policy_d2()
