from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import relationship

from database import Base


class VerificationCase(Base):
    __tablename__ = "verification_cases"

    id = Column(Integer, primary_key=True, index=True)
    case_name = Column(String(255), nullable=False, index=True)
    target_path = Column(String(1024), nullable=False)
    status = Column(String(50), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    fingerprints = relationship("Fingerprint", back_populates="verification_case", cascade="all, delete-orphan")
    risk_assessments = relationship("RiskAssessment", back_populates="verification_case", cascade="all, delete-orphan")


class Fingerprint(Base):
    __tablename__ = "fingerprints"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("verification_cases.id"), nullable=False)
    hash_value = Column(String(128), nullable=False, unique=True, index=True)
    source_path = Column(String(1024), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    verification_case = relationship("VerificationCase", back_populates="fingerprints")


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("verification_cases.id"), nullable=False)
    risk_score = Column(Float, nullable=False)
    explanation = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    verification_case = relationship("VerificationCase", back_populates="risk_assessments")


class StorageDevice(Base):
    __tablename__ = "storage_devices"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String(64), nullable=False, unique=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    model = Column(String(255), nullable=False, default="Unknown")
    manufacturer = Column(String(255), nullable=False, default="Unknown")
    device_type = Column(String(50), nullable=False, default="unknown")
    capacity = Column(String(100), nullable=False, default="Unknown")
    interface = Column(String(50), nullable=False, default="unknown")
    filesystem = Column(String(50), nullable=False, default="unknown")
    mount_point = Column(String(512), nullable=False, default="Unmounted")
    read_only = Column(Boolean, nullable=False, default=False)
    health_info = Column(String(100), nullable=False, default="Unknown")
    raw_metadata = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="active")
    serial_number = Column(String(128), nullable=True, default="Unknown")
    discovery_source = Column(String(50), nullable=True, default="mock")
    metadata_completeness = Column(Float, nullable=True, default=1.0)
    capabilities_json = Column(Text, nullable=True)
    scanned_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class DeviceFingerprint(Base):
    __tablename__ = "device_fingerprints"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    device_name = Column(String(255), nullable=False)
    predicted_category = Column(String(100), nullable=False)
    confidence = Column(Float, nullable=False)
    model_version = Column(String(50), nullable=False, default="ASVRF-RF-v1.0")
    is_simulated_data = Column(Boolean, nullable=False, default=True)
    uncertainty_warning = Column(Text, nullable=True)
    input_attributes = Column(Text, nullable=True)
    feature_importance = Column(Text, nullable=True)
    recognition_status = Column(String(50), nullable=True, default="RECOGNIZED")
    metadata_completeness = Column(Float, nullable=True, default=1.0)
    calibrated = Column(Boolean, nullable=True, default=True)
    probabilities_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SanitizationCase(Base):
    __tablename__ = "sanitization_cases"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(String(64), nullable=False, unique=True, index=True)
    title = Column(String(255), nullable=False)
    owner = Column(String(120), nullable=False, default="operator")
    purpose = Column(String(255), nullable=False, default="Sanitization verification")
    data_sensitivity = Column(String(50), nullable=False, default="high")
    disposition = Column(String(50), nullable=False, default="external_transfer")
    encryption_status = Column(String(50), nullable=False, default="none")
    device_id = Column(String(64), nullable=False, index=True)
    status = Column(String(64), nullable=False, default="registered")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PolicyDecision(Base):
    __tablename__ = "policy_decisions"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(String(64), nullable=False, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    policy_version = Column(String(64), nullable=False)
    data_sensitivity = Column(String(50), nullable=False)
    disposition = Column(String(50), nullable=False)
    device_capabilities_json = Column(Text, nullable=False)
    recommended_action = Column(String(50), nullable=False)
    recommended_method = Column(String(255), nullable=False)
    capability_compatible = Column(Boolean, nullable=False, default=True)
    unsupported_capabilities_json = Column(Text, nullable=True)
    baseline_action = Column(String(50), nullable=True)
    baseline_compatible = Column(Boolean, nullable=True, default=True)
    rationale = Column(Text, nullable=False)
    standards_reference = Column(Text, nullable=False)
    reviewer = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SanitizationJob(Base):
    __tablename__ = "sanitization_jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String(64), nullable=False, unique=True, index=True)
    case_id = Column(String(64), nullable=False, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    policy_decision_id = Column(Integer, nullable=True)
    approved_method = Column(String(255), nullable=False)
    operator = Column(String(120), nullable=False)
    approver = Column(String(120), nullable=True)
    approval_timestamp = Column(DateTime(timezone=True), nullable=True)
    approval_notes = Column(Text, nullable=True)
    target_confirmed = Column(Boolean, nullable=False, default=False)
    confirmed_device_id = Column(String(64), nullable=True)
    confirmed_device_node = Column(String(255), nullable=True)
    execution_mode = Column(String(50), nullable=False, default="dry_run")
    command_preview = Column(Text, nullable=True)
    tool_name = Column(String(120), nullable=False, default="asvrf-sanitizer-adapter")
    tool_version = Column(String(50), nullable=False, default="1.0.0")
    execution_status = Column(String(50), nullable=False, default="pending_approval")
    error_code = Column(String(64), nullable=True)
    execution_log = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)


class VerificationRecord(Base):
    __tablename__ = "verification_records"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(String(64), nullable=False, index=True)
    job_id = Column(String(64), nullable=False, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    verification_procedure = Column(String(120), nullable=False)
    outcome = Column(String(50), nullable=False)
    coverage_pct = Column(Float, nullable=False, default=0.0)
    sampled_sectors = Column(Integer, nullable=False, default=0)
    limitations = Column(Text, nullable=False)
    verified_by = Column(String(120), nullable=False, default="asvrf-verifier")
    verified_at = Column(DateTime(timezone=True), server_default=func.now())


class EvidenceItem(Base):
    __tablename__ = "evidence_items"

    id = Column(Integer, primary_key=True, index=True)
    evidence_id = Column(String(64), nullable=False, unique=True, index=True)
    case_id = Column(String(64), nullable=False, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    source_path = Column(String(1024), nullable=False)
    acquisition_scope = Column(String(50), nullable=False, default="physical")
    tool_name = Column(String(120), nullable=False, default="asvrf-forensic-inspector")
    tool_version = Column(String(50), nullable=False, default="1.0.0")
    sha256_hash = Column(String(128), nullable=False)
    expected_sha256 = Column(String(128), nullable=True)
    hash_verified = Column(Boolean, nullable=False, default=True)
    coverage_pct = Column(Float, nullable=False, default=100.0)
    recovered_artifact_count = Column(Integer, nullable=False, default=0)
    residual_nonzero_ratio = Column(Float, nullable=False, default=0.0)
    signature_hits_json = Column(Text, nullable=True)
    metadata_remnants_found = Column(Boolean, nullable=False, default=False)
    unallocated_entropy = Column(Float, nullable=False, default=0.0)
    provenance_complete = Column(Boolean, nullable=False, default=True)
    limitations = Column(Text, nullable=False)
    acquired_by = Column(String(120), nullable=False, default="forensic-analyst")
    acquired_at = Column(DateTime(timezone=True), server_default=func.now())


class EvidenceQuality(Base):
    __tablename__ = "evidence_qualities"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(String(64), nullable=False, index=True)
    hash_valid = Column(Boolean, nullable=False)
    provenance_complete = Column(Boolean, nullable=False)
    acquisition_completeness = Column(Float, nullable=False)
    coverage_pct = Column(Float, nullable=False)
    identity_consistent = Column(Boolean, nullable=False)
    sanitization_verified = Column(Boolean, nullable=False)
    contradiction_flags_json = Column(Text, nullable=False)
    hard_gate_status = Column(String(64), nullable=False)
    failed_gates_json = Column(Text, nullable=False)
    limitations = Column(Text, nullable=False)
    evaluated_at = Column(DateTime(timezone=True), server_default=func.now())


class EafraRiskAssessment(Base):
    __tablename__ = "eafra_risk_assessments"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(String(64), nullable=False, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    model_version = Column(String(64), nullable=False)
    policy_version = Column(String(64), nullable=False)
    input_snapshot_json = Column(Text, nullable=False)
    class_probabilities_json = Column(Text, nullable=True)
    predicted_risk_class = Column(String(50), nullable=True)
    decision_state = Column(String(64), nullable=False)
    confidence = Column(Float, nullable=False, default=0.0)
    predictive_entropy = Column(Float, nullable=False, default=0.0)
    uncertainty_flag = Column(Boolean, nullable=False, default=False)
    abstained = Column(Boolean, nullable=False, default=False)
    abstention_reason = Column(Text, nullable=True)
    operational_summary_json = Column(Text, nullable=True)
    forensic_summary_json = Column(Text, nullable=True)
    quality_summary_json = Column(Text, nullable=True)
    shap_attributions_json = Column(Text, nullable=True)
    policy_reasons_json = Column(Text, nullable=True)
    gate_reasons_json = Column(Text, nullable=True)
    recommended_next_action = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Certificate(Base):
    __tablename__ = "certificates"

    id = Column(Integer, primary_key=True, index=True)
    certificate_id = Column(String(64), nullable=False, unique=True, index=True)
    case_id = Column(String(64), nullable=False, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    snapshot_hash = Column(String(128), nullable=False)
    execution_summary = Column(Text, nullable=False)
    verification_summary = Column(Text, nullable=False)
    forensic_summary = Column(Text, nullable=False)
    ai_risk_summary = Column(Text, nullable=False)
    limitations = Column(Text, nullable=False)
    model_version = Column(String(64), nullable=False)
    policy_version = Column(String(64), nullable=False)
    evidence_refs_json = Column(Text, nullable=False)
    issued_by = Column(String(120), nullable=False, default="asvrf-governance")
    issued_at = Column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(64), nullable=False, unique=True, index=True)
    case_id = Column(String(64), nullable=True, index=True)
    actor = Column(String(120), nullable=False, default="system")
    action = Column(String(120), nullable=False)
    target_type = Column(String(64), nullable=False)
    target_id = Column(String(128), nullable=False)
    details_json = Column(Text, nullable=False)
    event_hash = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AuthUser(Base):
    __tablename__ = "auth_users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), nullable=False, unique=True, index=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(32), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("auth_users.id"), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
