import json
from typing import Any, Dict, List

from services.device_scanner import infer_device_capabilities

POLICY_VERSION = "ASVRF-POL-2026.1-NIST800-88r2"

STANDARDS_DISCLAIMER = (
    "Mapped to NIST SP 800-88 Rev. 2 (26 Sept 2025) and ISO/IEC 27040:2024 guidance. "
    "Software policy mapping provides decision support and is NOT formal compliance certification."
)


def evaluate_device_independent_baseline(data_sensitivity: str, disposition: str) -> tuple[str, str]:
    """
    Device-independent rule baseline (for Hypothesis H1 comparison).
    Ignores media architecture (e.g., NAND wear-leveling, write-block, capability support).
    """
    if disposition == "disposal_recycle" or data_sensitivity == "restricted":
        return "Destroy", "Physical destruction (generic rule)"
    if data_sensitivity == "high" or disposition in ("external_transfer", "repair_rma"):
        return "Purge", "Generic single-pass overwrite / purge"
    return "Clear", "Standard logical overwrite"


def evaluate_sanitization_policy(
    device_dict: Dict[str, Any],
    data_sensitivity: str,
    disposition: str,
    encryption_status: str = "none",
    predicted_category: str | None = None,
) -> Dict[str, Any]:
    """
    Deterministic, device-aware sanitization planner aligned with NIST SP 800-88 Rev. 2.
    Distinguishes Clear, Purge, Destroy, and Review Required based on media technology,
    controller capabilities, write-protection, SMART health, sensitivity, and disposition.
    """
    raw_caps = device_dict.get("capabilities_json")
    if isinstance(raw_caps, str) and raw_caps.strip():
        try:
            caps = json.loads(raw_caps)
        except Exception:
            caps = infer_device_capabilities(device_dict)
    elif isinstance(raw_caps, dict):
        caps = raw_caps
    else:
        caps = infer_device_capabilities(device_dict)

    media_type = (device_dict.get("device_type") or "unknown").strip()
    media_lower = media_type.lower()
    unsupported: List[str] = []
    rationale_parts: List[str] = []

    if predicted_category:
        rationale_parts.append(f"ADFI category context: {predicted_category}.")

    if caps.get("write_blocked"):
        unsupported.append("All logical/firmware write-dependent methods blocked by OS/hardware read-only state.")
    if not caps.get("supports_nvme_sanitize") and "nvme" in media_lower:
        unsupported.append("NVMe Sanitize command unsupported or blocked.")
    if not caps.get("supports_ata_secure_erase") and ("hdd" in media_lower or "sata ssd" in media_lower):
        unsupported.append("ATA Secure Erase unsupported or blocked.")
    if caps.get("wear_leveling_present"):
        unsupported.append("Block-overwrite alone cannot guarantee Purge across wear-leveled / over-provisioned flash blocks.")

    # Baseline comparison (device-independent)
    baseline_action, _ = evaluate_device_independent_baseline(data_sensitivity, disposition)
    baseline_compatible = True
    if baseline_action in ("Clear", "Purge") and (caps.get("write_blocked") or media_lower == "unknown"):
        baseline_compatible = False
    if baseline_action == "Purge" and "usb" in media_lower:
        # Generic overwrite baseline is unsafe/incompatible for Purge on USB flash
        baseline_compatible = False

    # Device-aware policy decision
    if media_lower == "unknown" or caps.get("write_blocked"):
        if disposition == "disposal_recycle" or data_sensitivity == "restricted":
            action = "Destroy"
            method = "NIST-800-88r2: Destroy — Physical Shredding / Disintegration"
            compatible = True
            rationale_parts.append(
                "Target media is unknown or write-blocked; physical destruction is required for restricted/disposal context."
            )
        else:
            action = "Review Required"
            method = "Manual Authorization & Physical Inspection Required (Write-Blocked or Unknown Media)"
            compatible = False
            rationale_parts.append(
                "Device is write-blocked or media type is unknown; automated software sanitization cannot proceed safely."
            )
    elif disposition == "disposal_recycle" or data_sensitivity == "restricted":
        if disposition != "disposal_recycle" and (
            caps.get("supports_nvme_sanitize")
            or caps.get("supports_ata_secure_erase")
            or (caps.get("supports_crypto_erase") and encryption_status == "hardware_sed")
        ):
            action = "Purge"
            method = (
                "NIST-800-88r2: Purge — NVMe Sanitize (Block/Crypto Erase)"
                if caps.get("supports_nvme_sanitize")
                else "NIST-800-88r2: Purge — ATA Enhanced Security Erase / SED Crypto Erase"
            )
            compatible = True
        else:
            action = "Destroy"
            method = "NIST-800-88r2: Destroy — Degaussing (magnetic) / Shredding & Crushing"
            compatible = True
        rationale_parts.append(
            f"Disposition '{disposition}' and sensitivity '{data_sensitivity}' mandate high-assurance Purge or Destroy."
        )
    elif data_sensitivity == "high" or disposition in ("external_transfer", "repair_rma"):
        if caps.get("smart_failed"):
            action = "Destroy"
            method = "NIST-800-88r2: Destroy — Physical Destruction (SMART/Controller Fault Detected)"
            compatible = True
            rationale_parts.append(
                "SMART health indicates media degradation/reallocated sectors; software Purge may leave unreachable blocks."
            )
        elif "usb" in media_lower:
            action = "Destroy"
            method = "NIST-800-88r2: Destroy — Physical Shredding / Pulverization (USB Flash)"
            compatible = True
            rationale_parts.append(
                "Removable USB flash lacks reliable controller-level Purge commands; physical destruction prevents flash remanence."
            )
        elif caps.get("supports_nvme_sanitize"):
            action = "Purge"
            if encryption_status == "hardware_sed" and caps.get("supports_crypto_erase"):
                method = "NIST-800-88r2: Purge — NVMe Cryptographic Erase + Sanitize Verification"
            else:
                method = "NIST-800-88r2: Purge — NVMe Sanitize Block Erase"
            compatible = True
            rationale_parts.append("NVMe SSD supports controller-level Sanitize/Crypto Erase addressing over-provisioned NAND.")
        elif caps.get("supports_ata_secure_erase"):
            action = "Purge"
            if encryption_status == "hardware_sed" and caps.get("supports_crypto_erase"):
                method = "NIST-800-88r2: Purge — SED Cryptographic Erase + Enhanced Security Erase"
            else:
                method = "NIST-800-88r2: Purge — ATA Enhanced Security Erase"
            compatible = True
            rationale_parts.append("SATA drive supports ATA Security Erase covering HPA/DCO and remapped sectors.")
        else:
            action = "Destroy"
            method = "NIST-800-88r2: Destroy — Physical Destruction (Purge Capability Unavailable)"
            compatible = True
            rationale_parts.append("Device lacks verifiable controller Purge support for high-sensitivity transfer.")
    else:
        # Low / moderate sensitivity for internal reuse
        if caps.get("supports_overwrite"):
            action = "Clear"
            method = "NIST-800-88r2: Clear — Single-Pass Zero/Pattern Overwrite + Readback Verification"
            compatible = True
            rationale_parts.append(
                "Low/moderate internal reuse permits NIST Clear via verified overwrite; note flash wear-leveling caveat."
            )
        else:
            action = "Review Required"
            method = "Manual Review — Overwrite Capability Unavailable"
            compatible = False
            rationale_parts.append("Device cannot accept overwrite commands.")

    return {
        "policy_version": POLICY_VERSION,
        "device_capabilities": caps,
        "recommended_action": action,
        "recommended_method": method,
        "capability_compatible": compatible,
        "unsupported_capabilities": unsupported,
        "baseline_action": baseline_action,
        "baseline_compatible": baseline_compatible,
        "rationale": " ".join(rationale_parts),
        "standards_reference": STANDARDS_DISCLAIMER,
    }
