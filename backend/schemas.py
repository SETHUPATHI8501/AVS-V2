from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VerificationCaseCreate(BaseModel):
    case_name: str = Field(min_length=1, max_length=255)
    target_path: str = Field(min_length=1, max_length=1024)


class VerificationCaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_name: str
    target_path: str
    status: str
    created_at: datetime | None = None


class FingerprintRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    hash_value: str
    source_path: str
    created_at: datetime | None = None


class RiskAssessmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    risk_score: float
    explanation: str
    created_at: datetime | None = None


class VerificationResult(BaseModel):
    case: VerificationCaseRead
    fingerprints: list[FingerprintRead]
    risk_assessment: RiskAssessmentRead


class StorageDeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: str
    name: str
    model: str
    manufacturer: str
    device_type: str
    capacity: str
    interface: str
    filesystem: str
    mount_point: str
    read_only: bool
    health_info: str
    raw_metadata: str | None = None
    status: str
    serial_number: str | None = "Unknown"
    discovery_source: str | None = "mock"
    metadata_completeness: float | None = 1.0
    capabilities_json: str | None = None
    scanned_at: datetime | None = None


class StorageDeviceScanRequest(BaseModel):
    use_mock: bool | None = False


class StorageDeviceScanResponse(BaseModel):
    status: str
    count: int
    platform_supported: bool
    platform_name: str
    message: str
    devices: list[StorageDeviceRead]


class LocalStorageDeviceRegistration(BaseModel):
    client_instance_id: UUID
    local_device_id: str = Field(pattern=r"^DEV-[A-F0-9]{8}$")
    model: str = Field(default="Unknown", max_length=255)
    manufacturer: str = Field(default="Unknown", max_length=255)
    device_type: str = Field(default="unknown", max_length=50)
    capacity: str = Field(default="Unknown", max_length=100)
    interface: str = Field(default="unknown", max_length=50)
    filesystem: str = Field(default="unknown", max_length=50)
    read_only: bool = False


class DeviceFingerprintPredictRequest(BaseModel):
    device_id: str


class DeviceMetadataProfileRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)


class DeviceMetadataProfileRead(BaseModel):
    profile_type: Literal["live_device_metadata"]
    device_id: str
    metadata_sha256: str
    hash_scope: Literal["normalized_inventory_metadata"]
    captured_at: datetime
    generated_at: datetime
    attributes: dict[str, Any]
    limitations: list[str]


class DeviceFingerprintRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: str
    device_name: str
    predicted_category: str
    confidence: float
    model_version: str
    is_simulated_data: bool
    uncertainty_warning: str | None = None
    input_attributes: str | None = None
    feature_importance: str | None = None
    recognition_status: str | None = "RECOGNIZED"
    metadata_completeness: float | None = 1.0
    calibrated: bool | None = True
    probabilities_json: str | None = None
    created_at: datetime | None = None


class FingerprintHistoryResponse(BaseModel):
    count: int
    history: list[DeviceFingerprintRead]


class SanitizationCaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    owner: str = Field(min_length=1, max_length=120, default="forensic-operator")
    purpose: str = Field(min_length=1, max_length=255, default="Media sanitization & recovery risk assessment")
    data_sensitivity: Literal["low", "moderate", "high", "restricted"] = "high"
    disposition: Literal["internal_reuse", "external_transfer", "repair_rma", "disposal_recycle"] = "external_transfer"
    encryption_status: Literal["none", "software_fde", "hardware_sed"] = "none"
    device_id: str = Field(min_length=1, max_length=64)


class SanitizationCaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: str
    title: str
    owner: str
    purpose: str
    data_sensitivity: str
    disposition: str
    encryption_status: str
    device_id: str
    status: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PolicyPlanRequest(BaseModel):
    case_id: str
    reviewer: str | None = "policy-engine"
    override_sensitivity: Literal["low", "moderate", "high", "restricted"] | None = None
    override_disposition: Literal["internal_reuse", "external_transfer", "repair_rma", "disposal_recycle"] | None = None


class PolicyDecisionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: str
    device_id: str
    policy_version: str
    data_sensitivity: str
    disposition: str
    device_capabilities_json: str
    recommended_action: str
    recommended_method: str
    capability_compatible: bool
    unsupported_capabilities_json: str | None = None
    baseline_action: str | None = None
    baseline_compatible: bool | None = True
    rationale: str
    standards_reference: str
    reviewer: str | None = None
    created_at: datetime | None = None


class SanitizationExecuteRequest(BaseModel):
    case_id: str
    operator: str = Field(min_length=1, max_length=120)
    approver: str | None = None
    approver_password: str | None = Field(default=None, min_length=1, max_length=128)
    approved: bool = False
    approval_notes: str | None = ""
    confirmed_device_id: str | None = None
    confirmed_device_node: str | None = None
    confirmed_device_serial: str | None = None
    erase_confirmation: str | None = None
    acknowledge_data_loss: bool = False
    execution_mode: Literal["dry_run", "controlled_test_file", "simulated_adapter", "physical"] = "dry_run"
    test_file_path: str | None = None
    simulate_failure: bool = False


class SanitizationJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: str
    case_id: str
    device_id: str
    policy_decision_id: int | None = None
    approved_method: str
    operator: str
    approver: str | None = None
    approval_timestamp: datetime | None = None
    approval_notes: str | None = None
    target_confirmed: bool
    confirmed_device_id: str | None = None
    confirmed_device_node: str | None = None
    execution_mode: str
    command_preview: str | None = None
    tool_name: str
    tool_version: str
    execution_status: str
    error_code: str | None = None
    execution_log: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class VerificationRunRequest(BaseModel):
    case_id: str
    job_id: str | None = None
    verification_procedure: Literal[
        "full_readback_zero_check",
        "sample_sector_entropy_check",
        "smart_sanitize_status_check",
    ] = "full_readback_zero_check"
    verified_by: str = "asvrf-verifier"
    simulate_outcome: Literal["passed", "failed", "partial", "unknown"] | None = None
    coverage_pct: float | None = Field(default=None, ge=0.0, le=100.0)


class VerificationRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: str
    job_id: str
    device_id: str
    verification_procedure: str
    outcome: str
    coverage_pct: float
    sampled_sectors: int
    limitations: str
    verified_by: str
    verified_at: datetime | None = None


class ForensicAcquireRequest(BaseModel):
    case_id: str
    device_id: str | None = None
    source_path: str | None = None
    acquisition_scope: Literal["physical", "logical", "targeted_sample"] = "physical"
    coverage_pct: float = Field(default=98.0, ge=0.0, le=100.0)
    expected_sha256: str | None = None
    force_hash_mismatch: bool = False
    omit_provenance: bool = False
    recovered_artifact_count: int | None = Field(default=None, ge=0)
    residual_nonzero_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    signature_hits: list[str] | None = None
    metadata_remnants_found: bool | None = None
    unallocated_entropy: float | None = Field(default=None, ge=0.0, le=8.0)
    acquired_by: str = "forensic-analyst"


class EvidenceItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evidence_id: str
    case_id: str
    device_id: str
    source_path: str
    acquisition_scope: str
    tool_name: str
    tool_version: str
    sha256_hash: str
    expected_sha256: str | None = None
    hash_verified: bool
    coverage_pct: float
    recovered_artifact_count: int
    residual_nonzero_ratio: float
    signature_hits_json: str | None = None
    metadata_remnants_found: bool
    unallocated_entropy: float
    provenance_complete: bool
    limitations: str
    acquired_by: str
    acquired_at: datetime | None = None


class EvidenceQualityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: str
    hash_valid: bool
    provenance_complete: bool
    acquisition_completeness: float
    coverage_pct: float
    identity_consistent: bool
    sanitization_verified: bool
    contradiction_flags_json: str
    hard_gate_status: str
    failed_gates_json: str
    limitations: str
    evaluated_at: datetime | None = None


class EafraRiskRunRequest(BaseModel):
    case_id: str
    abstention_confidence_threshold: float = Field(default=0.60, ge=0.25, le=0.95)


class EafraRiskAssessmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: str
    device_id: str
    model_version: str
    policy_version: str
    input_snapshot_json: str
    class_probabilities_json: str | None = None
    predicted_risk_class: str | None = None
    decision_state: str
    confidence: float
    predictive_entropy: float
    uncertainty_flag: bool
    abstained: bool
    abstention_reason: str | None = None
    operational_summary_json: str | None = None
    forensic_summary_json: str | None = None
    quality_summary_json: str | None = None
    shap_attributions_json: str | None = None
    policy_reasons_json: str | None = None
    gate_reasons_json: str | None = None
    recommended_next_action: str
    created_at: datetime | None = None


class CertificateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    certificate_id: str
    case_id: str
    device_id: str
    snapshot_hash: str
    execution_summary: str
    verification_summary: str
    forensic_summary: str
    ai_risk_summary: str
    limitations: str
    model_version: str
    policy_version: str
    evidence_refs_json: str
    issued_by: str
    issued_at: datetime | None = None


class AuditEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: str
    case_id: str | None = None
    actor: str
    action: str
    target_type: str
    target_id: str
    details_json: str
    event_hash: str
    created_at: datetime | None = None


class AuthUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class LoginResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"]
    expires_at: datetime
    user: AuthUserRead


class UserCreateRequest(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9._-]{3,64}$")
    password: str = Field(min_length=14, max_length=128)
    role: Literal["admin", "operator", "approver", "auditor"]


class UserUpdateRequest(BaseModel):
    role: Literal["admin", "operator", "approver", "auditor"] | None = None
    is_active: bool | None = None


class UserPasswordResetRequest(BaseModel):
    password: str = Field(min_length=14, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=14, max_length=128)


class CaseBundleResponse(BaseModel):
    case: SanitizationCaseRead
    device: StorageDeviceRead | None = None
    fingerprint: DeviceFingerprintRead | None = None
    policy_decision: PolicyDecisionRead | None = None
    sanitization_jobs: list[SanitizationJobRead] = []
    verifications: list[VerificationRecordRead] = []
    evidence_items: list[EvidenceItemRead] = []
    evidence_quality: EvidenceQualityRead | None = None
    risk_assessment: EafraRiskAssessmentRead | None = None
    certificate: CertificateRead | None = None
    audit_events: list[AuditEventRead] = []


class GenericInfoResponse(BaseModel):
    status: str
    data: dict[str, Any]


class DashboardMediaMatrixRow(BaseModel):
    media_type: str
    registered_devices: int
    cases: int
    sanitization_runs: int
    trust_certificates: int


class DashboardFlowStage(BaseModel):
    key: str
    label: str
    count: int


class DashboardSummaryResponse(BaseModel):
    registered_devices: int
    sanitization_runs: int
    trust_certificates: int
    average_recovery_risk: float | None = None
    risk_assessments_in_average: int
    media_matrix: list[DashboardMediaMatrixRow]
    flowchart: list[DashboardFlowStage]
