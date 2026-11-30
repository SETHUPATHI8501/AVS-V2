import React, { useEffect, useState } from 'react';
import deviceService from '../services/deviceService';
import workflowService from '../services/workflowService';

const STEPS = [
  { key: 'create', label: 'Create case' },
  { key: 'policy', label: 'Policy plan' },
  { key: 'sanitize', label: 'Sanitization' },
  { key: 'verify', label: 'Verification' },
  { key: 'forensics', label: 'Forensic evidence' },
  { key: 'risk', label: 'Risk assessment' },
  { key: 'certificate', label: 'Certificate' },
];

const INITIAL_FORM = {
  title: '',
  owner: 'forensic-operator',
  purpose: 'Media sanitization & recovery risk assessment',
  data_sensitivity: 'high',
  disposition: 'external_transfer',
  encryption_status: 'none',
  device_id: '',
  reviewer: 'policy-engine',
  policy_sensitivity: '',
  policy_disposition: '',
  operator: 'forensic-operator',
  approver: '',
  approved: false,
  approval_notes: '',
  confirmed_device_id: '',
  confirmed_device_node: '',
  execution_mode: 'dry_run',
  verification_procedure: 'full_readback_zero_check',
  verified_by: 'asvrf-verifier',
  acquisition_scope: 'physical',
  source_path: '',
  verification_coverage_pct: '100',
  evidence_coverage_pct: '98',
  expected_sha256: '',
  acquired_by: 'forensic-analyst',
  abstention_confidence_threshold: '0.60',
  issued_by: 'asvrf-governance',
};

const INITIAL_AUTOMATION_APPROVAL = {
  operator: 'forensic-operator',
  approver: '',
  approved: false,
  confirmed_device_id: '',
  confirmed_device_node: '',
  approval_notes: '',
};

function messageFrom(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (detail) return JSON.stringify(detail);
  return fallback;
}

function firstOrNull(items) {
  return Array.isArray(items) && items.length ? items[0] : null;
}

function stepForBundle(bundle) {
  if (bundle?.certificate) return 'certificate';
  if (bundle?.risk_assessment) return 'certificate';
  if (bundle?.evidence_items?.length) return 'risk';
  if (bundle?.verifications?.length) return 'forensics';

  const latestJob = firstOrNull(bundle?.sanitization_jobs);
  if (latestJob && latestJob.execution_status !== 'blocked') return 'verify';
  if (bundle?.policy_decision) return 'sanitize';
  return 'policy';
}

function fieldClass() {
  return 'form-control';
}

function Field({ label, id, ...props }) {
  return (
    <label className="workflow-field" htmlFor={id}>
      <span>{label}</span>
      <input id={id} className={fieldClass()} {...props} />
    </label>
  );
}

function SelectField({ label, id, options, ...props }) {
  return (
    <label className="workflow-field" htmlFor={id}>
      <span>{label}</span>
      <select id={id} className={fieldClass()} {...props}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>{option.label}</option>
        ))}
      </select>
    </label>
  );
}

function ResultCard({ title, data }) {
  if (!data) return null;
  return (
    <details className="json-record workflow-result">
      <summary>{title}</summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}

export default function CaseWorkflow() {
  const [form, setForm] = useState(INITIAL_FORM);
  const [devices, setDevices] = useState([]);
  const [cases, setCases] = useState([]);
  const [bundle, setBundle] = useState(null);
  const [step, setStep] = useState('create');
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [automationApproval, setAutomationApproval] = useState(INITIAL_AUTOMATION_APPROVAL);
  const [automationStatus, setAutomationStatus] = useState('');

  const caseId = bundle?.case?.case_id || '';
  const device = bundle?.device;
  const latestJob = firstOrNull(bundle?.sanitization_jobs);
  const latestVerification = firstOrNull(bundle?.verifications);
  const latestEvidence = firstOrNull(bundle?.evidence_items);
  const currentStepIndex = STEPS.findIndex((item) => item.key === step);

  useEffect(() => {
    let cancelled = false;

    async function loadInitialData() {
      setInitialLoading(true);
      const [deviceResult, caseResult] = await Promise.allSettled([
        deviceService.fetchDevices(),
        workflowService.listCases(),
      ]);

      if (cancelled) return;

      if (deviceResult.status === 'fulfilled') {
        setDevices(Array.isArray(deviceResult.value) ? deviceResult.value : []);
      } else {
        setError(messageFrom(deviceResult.reason, 'Unable to load storage devices.'));
      }

      if (caseResult.status === 'fulfilled') {
        const loadedCases = Array.isArray(caseResult.value) ? caseResult.value : [];
        setCases(loadedCases);
        if (loadedCases.length) {
          try {
            const latestBundle = await workflowService.getCaseBundle(loadedCases[0].case_id);
            if (!cancelled) {
              setBundle(latestBundle);
              setStep(stepForBundle(latestBundle));
            }
          } catch (requestError) {
            if (!cancelled) {
              setError(messageFrom(requestError, 'Unable to retrieve the latest case.'));
            }
          }
        }
      } else if (deviceResult.status === 'fulfilled') {
        setError(messageFrom(caseResult.reason, 'Unable to load case records.'));
      }
      if (!cancelled) setInitialLoading(false);
    }

    loadInitialData();
    return () => { cancelled = true; };
  }, []);

  function updateField(name, value) {
    setForm((current) => ({ ...current, [name]: value }));
  }

  async function refreshDevices() {
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const result = await deviceService.scanDevices({ use_mock: false });
      setDevices(Array.isArray(result.devices) ? result.devices : []);
      setNotice(result.message || `Detected ${result.count || 0} connected storage device(s).`);
    } catch (requestError) {
      setError(messageFrom(requestError, 'Unable to scan for storage devices.'));
    } finally {
      setLoading(false);
    }
  }

  async function selectCase(selectedCaseId) {
    setError('');
    setNotice('');
    setAutomationStatus('');
    setAutomationApproval({ ...INITIAL_AUTOMATION_APPROVAL });
    if (!selectedCaseId) {
      setBundle(null);
      setStep('create');
      return;
    }

    setLoading(true);
    try {
      const response = await workflowService.getCaseBundle(selectedCaseId);
      setBundle(response);
      setStep(stepForBundle(response));
    } catch (requestError) {
      setError(messageFrom(requestError, 'Unable to retrieve the selected case.'));
    } finally {
      setLoading(false);
    }
  }

  function startNewCase() {
    setBundle(null);
    setStep('create');
    setError('');
    setNotice('');
    setAutomationStatus('');
    setAutomationApproval({ ...INITIAL_AUTOMATION_APPROVAL });
  }

  async function handleCreateCase(event) {
    event.preventDefault();
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const created = await workflowService.createCase({
        title: form.title.trim(),
        owner: form.owner.trim(),
        purpose: form.purpose.trim(),
        data_sensitivity: form.data_sensitivity,
        disposition: form.disposition,
        encryption_status: form.encryption_status,
        device_id: form.device_id,
      });
      setCases((current) => [created, ...current.filter((item) => item.case_id !== created.case_id)]);
      setBundle({
        case: created,
        device: devices.find((item) => item.device_id === created.device_id) || null,
        sanitization_jobs: [],
        verifications: [],
        evidence_items: [],
        audit_events: [],
      });
      setAutomationApproval({ ...INITIAL_AUTOMATION_APPROVAL });
      setAutomationStatus('');
      setStep('policy');
      setNotice(`Case ${created.case_id} was created.`);
    } catch (requestError) {
      setError(messageFrom(requestError, 'Unable to create the case.'));
    } finally {
      setLoading(false);
    }
  }

  async function runStage(action, nextStep, fallback) {
    if (!caseId) return;
    setLoading(true);
    setError('');
    setNotice('');
    try {
      await action();
      const response = await workflowService.getCaseBundle(caseId);
      setBundle(response);
      setStep(nextStep);
    } catch (requestError) {
      setError(messageFrom(requestError, fallback));
    } finally {
      setLoading(false);
    }
  }

  function handlePolicyPlan(event) {
    event.preventDefault();
    const payload = { case_id: caseId, reviewer: form.reviewer.trim() };
    if (form.policy_sensitivity) payload.override_sensitivity = form.policy_sensitivity;
    if (form.policy_disposition) payload.override_disposition = form.policy_disposition;
    return runStage(
      () => workflowService.planPolicy(payload),
      'sanitize',
      'Policy planning failed.'
    );
  }

  function handleSanitization(event) {
    event.preventDefault();
    return runStage(
      () => workflowService.executeSanitization({
        case_id: caseId,
        operator: form.operator.trim(),
        approver: form.approver.trim(),
        approved: form.approved,
        approval_notes: form.approval_notes.trim(),
        confirmed_device_id: form.confirmed_device_id.trim(),
        confirmed_device_node: form.confirmed_device_node.trim(),
        execution_mode: form.execution_mode,
      }),
      'verify',
      'Sanitization execution failed.'
    );
  }

  function handleVerification(event) {
    event.preventDefault();
    const payload = {
      case_id: caseId,
      verification_procedure: form.verification_procedure,
      verified_by: form.verified_by.trim(),
    };
    if (form.verification_coverage_pct !== '') {
      payload.coverage_pct = Number(form.verification_coverage_pct);
    }
    return runStage(
      () => workflowService.verifySanitization(payload),
      'forensics',
      'Verification failed.'
    );
  }

  function handleForensics(event) {
    event.preventDefault();
    const payload = {
      case_id: caseId,
      device_id: bundle.case.device_id,
      acquisition_scope: form.acquisition_scope,
      coverage_pct: Number(form.evidence_coverage_pct),
      acquired_by: form.acquired_by.trim(),
    };
    if (form.source_path.trim()) payload.source_path = form.source_path.trim();
    if (form.expected_sha256.trim()) payload.expected_sha256 = form.expected_sha256.trim();
    return runStage(
      () => workflowService.acquireForensics(payload),
      'risk',
      'Forensic acquisition failed.'
    );
  }

  function handleRiskAssessment(event) {
    event.preventDefault();
    return runStage(
      () => workflowService.assessRisk({
        case_id: caseId,
        abstention_confidence_threshold: Number(form.abstention_confidence_threshold),
      }),
      'certificate',
      'Risk assessment failed.'
    );
  }

  async function handleCertificate(event) {
    event.preventDefault();
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const certificate = await workflowService.issueCertificate(caseId, form.issued_by.trim());
      setBundle((current) => current ? { ...current, certificate } : current);
      setStep('certificate');
      setNotice('The certificate was issued and added to the case record.');
      try {
        const response = await workflowService.getCaseBundle(caseId);
        setBundle(response);
      } catch (refreshError) {
        setError(`Certificate issued, but the case bundle could not be refreshed: ${messageFrom(refreshError, 'request failed')}`);
      }
    } catch (requestError) {
      setError(messageFrom(requestError, 'Certificate issuance failed.'));
    } finally {
      setLoading(false);
    }
  }

  async function handleAutomateWorkflow() {
    if (!caseId || !automationReady) return;
    setLoading(true);
    setError('');
    setNotice('');
    setAutomationStatus('Starting safe workflow...');

    async function runAction(label, action) {
      setAutomationStatus(`${label}...`);
      await action();
      const updatedBundle = await workflowService.getCaseBundle(caseId);
      setBundle(updatedBundle);
      setStep(stepForBundle(updatedBundle));
      return updatedBundle;
    }

    try {
      let currentBundle = bundle;

      if (!currentBundle.policy_decision) {
        currentBundle = await runAction(
          'Planning sanitization policy',
          () => workflowService.planPolicy({
            case_id: caseId,
            reviewer: form.reviewer.trim() || 'policy-engine',
          })
        );
      }

      const currentJob = firstOrNull(currentBundle.sanitization_jobs);
      if (!currentJob || currentJob.execution_status === 'blocked') {
        currentBundle = await runAction(
          'Running approved dry-run sanitization',
          () => workflowService.executeSanitization({
            case_id: caseId,
            operator: automationApproval.operator.trim(),
            approver: automationApproval.approver.trim(),
            approved: automationApproval.approved,
            approval_notes: automationApproval.approval_notes.trim(),
            confirmed_device_id: automationApproval.confirmed_device_id.trim(),
            confirmed_device_node: automationApproval.confirmed_device_node.trim(),
            execution_mode: 'dry_run',
          })
        );
      }

      const latestJob = firstOrNull(currentBundle.sanitization_jobs);
      const matchingVerification = currentBundle.verifications?.some(
        (item) => item.job_id === latestJob?.job_id
      );
      if (latestJob && !matchingVerification) {
        currentBundle = await runAction(
          'Recording sanitization verification',
          () => workflowService.verifySanitization({
            case_id: caseId,
            job_id: latestJob.job_id,
            verification_procedure: 'full_readback_zero_check',
            verified_by: 'asvrf-verifier',
          })
        );
      }

      if (!currentBundle.evidence_items?.length) {
        currentBundle = await runAction(
          'Recording forensic evidence manifest',
          () => workflowService.acquireForensics({
            case_id: caseId,
            device_id: currentBundle.case.device_id,
            acquisition_scope: 'physical',
            coverage_pct: 98,
            acquired_by: 'forensic-analyst',
          })
        );
      }

      if (!currentBundle.risk_assessment) {
        currentBundle = await runAction(
          'Assessing recovery risk',
          () => workflowService.assessRisk({
            case_id: caseId,
            abstention_confidence_threshold: 0.6,
          })
        );
      }

      if (!currentBundle.certificate) {
        currentBundle = await runAction(
          'Issuing governance certificate',
          () => workflowService.issueCertificate(caseId, 'asvrf-governance')
        );
      }

      setAutomationStatus(
        currentBundle.certificate
          ? `Workflow complete. Certificate ${currentBundle.certificate.certificate_id} is recorded.`
          : 'All available workflow stages are complete.'
      );
      setStep('certificate');
    } catch (requestError) {
      setAutomationStatus('Automation stopped; review the error and resume the case.');
      setError(messageFrom(requestError, 'Automated workflow failed.'));
      try {
        const updatedBundle = await workflowService.getCaseBundle(caseId);
        setBundle(updatedBundle);
        setStep(stepForBundle(updatedBundle));
      } catch (refreshError) {
        setError(
          `${messageFrom(requestError, 'Automated workflow failed.')} ` +
          `Unable to refresh case progress: ${messageFrom(refreshError, 'request failed')}`
        );
      }
    } finally {
      setLoading(false);
    }
  }

  function navigateToStep(key) {
    const targetIndex = STEPS.findIndex((item) => item.key === key);
    if (key !== 'create' && targetIndex < currentStepIndex) setStep(key);
  }

  const targetConfirmationMatches = Boolean(
    device &&
    form.confirmed_device_id.trim() === device.device_id &&
    form.confirmed_device_node.trim() === device.name
  );
  const sanitizationReady = Boolean(
    form.approved &&
    form.operator.trim() &&
    form.approver.trim() &&
    targetConfirmationMatches
  );
  const automationTargetMatches = Boolean(
    device &&
    automationApproval.confirmed_device_id.trim() === device.device_id &&
    automationApproval.confirmed_device_node.trim() === device.name
  );
  const automationReady = Boolean(
    automationApproval.approved &&
    automationApproval.operator.trim() &&
    automationApproval.approver.trim() &&
    automationTargetMatches &&
    !bundle?.certificate
  );

  return (
    <section className="case-workflow">
      <section className="workspace-panel">
        <div className="panel-heading">
          <div>
            <h2>Case workflow</h2>
            <p className="muted-text">Create or resume a case and record each API-backed workflow stage.</p>
          </div>
          <button type="button" className="button button-secondary workflow-action-button" onClick={startNewCase} disabled={loading || initialLoading}>
            New case
          </button>
        </div>

        <div className="workflow-case-controls">
          <label className="workflow-field" htmlFor="workflow-case-picker">
            <span>Resume an existing case</span>
            <select
              id="workflow-case-picker"
              className="form-control"
              value={caseId}
              onChange={(event) => selectCase(event.target.value)}
              disabled={loading || initialLoading}
            >
              <option value="">Create a new case</option>
              {cases.map((item) => (
                <option key={item.case_id} value={item.case_id}>
                  {item.title} · {item.case_id} · {item.status}
                </option>
              ))}
            </select>
          </label>
          {bundle?.case && (
            <div className="workflow-case-summary">
              <strong>{bundle.case.title}</strong>
              <span>{bundle.case.case_id} · {bundle.case.status}</span>
              <span>Device: {bundle.case.device_id}</span>
            </div>
          )}
        </div>

        {initialLoading && <p className="muted-text">Loading devices and cases...</p>}
        {error && <div className="module-error" role="alert">{error}</div>}
        {notice && <div className="workflow-notice" role="status">{notice}</div>}
      </section>

      <nav className="workflow-steps" aria-label="Case workflow progress">
        {STEPS.map((item, index) => {
          const completed = index < currentStepIndex;
          const active = item.key === step;
          return (
            <button
              key={item.key}
              type="button"
              className={`workflow-step${active ? ' active' : ''}${completed ? ' completed' : ''}`}
              onClick={() => navigateToStep(item.key)}
              disabled={!completed || item.key === 'create' || loading}
              aria-current={active ? 'step' : undefined}
            >
              <span>{String(index + 1).padStart(2, '0')}</span>
              {item.label}
            </button>
          );
        })}
      </nav>

      {step === 'create' && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Create a sanitization case</h3>
              <p className="muted-text">Choose a device already registered by the device scanner.</p>
            </div>
            <button type="button" className="button button-secondary workflow-action-button workflow-click-transparent" onClick={refreshDevices} disabled={loading}>
              {loading ? 'Scanning...' : 'Scan connected devices'}
            </button>
          </div>

          {!devices.length && !initialLoading && (
            <div className="empty-record">No device records are available. Scan connected devices to populate the selector.</div>
          )}

          <form onSubmit={handleCreateCase} className="workflow-form">
            <div className="workflow-form-grid">
              <Field id="case-title" label="Case title" value={form.title} onChange={(event) => updateField('title', event.target.value)} required maxLength={255} placeholder="Media disposal review" />
              <SelectField
                id="case-device"
                label="Storage device"
                value={form.device_id}
                onChange={(event) => updateField('device_id', event.target.value)}
                required
                options={[
                  { value: '', label: 'Select a scanned device' },
                  ...devices.map((item) => ({
                    value: item.device_id,
                    label: `${item.device_id} · ${item.model || item.name} · ${item.capacity || 'Capacity unknown'} · ${item.discovery_source === 'mock' ? 'Mock' : item.discovery_source === 'windows_powershell' ? 'Live Windows' : item.discovery_source === 'lsblk' ? 'Live Linux' : 'Unknown source'}`,
                  })),
                ]}
              />
              <Field id="case-owner" label="Case owner" value={form.owner} onChange={(event) => updateField('owner', event.target.value)} required maxLength={120} />
              <Field id="case-purpose" label="Purpose" value={form.purpose} onChange={(event) => updateField('purpose', event.target.value)} required maxLength={255} />
              <SelectField
                id="case-sensitivity"
                label="Data sensitivity"
                value={form.data_sensitivity}
                onChange={(event) => updateField('data_sensitivity', event.target.value)}
                options={['low', 'moderate', 'high', 'restricted'].map((value) => ({ value, label: value }))}
              />
              <SelectField
                id="case-disposition"
                label="Disposition"
                value={form.disposition}
                onChange={(event) => updateField('disposition', event.target.value)}
                options={[
                  { value: 'internal_reuse', label: 'Internal reuse' },
                  { value: 'external_transfer', label: 'External transfer' },
                  { value: 'repair_rma', label: 'Repair / RMA' },
                  { value: 'disposal_recycle', label: 'Disposal / recycle' },
                ]}
              />
              <SelectField
                id="case-encryption"
                label="Encryption status"
                value={form.encryption_status}
                onChange={(event) => updateField('encryption_status', event.target.value)}
                options={[
                  { value: 'none', label: 'None' },
                  { value: 'software_fde', label: 'Software full-disk encryption' },
                  { value: 'hardware_sed', label: 'Hardware self-encrypting drive' },
                ]}
              />
            </div>
            <button className="button button-primary workflow-action-button workflow-click-transparent" type="submit" disabled={loading || !devices.length}>
              {loading ? 'Creating case...' : 'Create case'}
            </button>
          </form>
        </section>
      )}

      {step === 'policy' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Policy plan</h3>
              <p className="muted-text">Review the device-aware recommendation before moving forward.</p>
            </div>
            <span className="status-pill">NIST SP 800-88 Rev. 2</span>
          </div>
          {bundle.policy_decision ? (
            <>
              <ResultCard title="Latest policy decision" data={bundle.policy_decision} />
              <button type="button" className="button button-primary" onClick={() => setStep('sanitize')}>Continue to sanitization</button>
            </>
          ) : (
            <form onSubmit={handlePolicyPlan} className="workflow-form">
              <div className="workflow-form-grid">
                <Field id="policy-reviewer" label="Reviewer" value={form.reviewer} onChange={(event) => updateField('reviewer', event.target.value)} required maxLength={120} />
                <SelectField
                  id="policy-sensitivity"
                  label="Sensitivity override (optional)"
                  value={form.policy_sensitivity}
                  onChange={(event) => updateField('policy_sensitivity', event.target.value)}
                  options={[
                    { value: '', label: 'Use case setting' },
                    ...['low', 'moderate', 'high', 'restricted'].map((value) => ({ value, label: value })),
                  ]}
                />
                <SelectField
                  id="policy-disposition"
                  label="Disposition override (optional)"
                  value={form.policy_disposition}
                  onChange={(event) => updateField('policy_disposition', event.target.value)}
                  options={[
                    { value: '', label: 'Use case setting' },
                    { value: 'internal_reuse', label: 'Internal reuse' },
                    { value: 'external_transfer', label: 'External transfer' },
                    { value: 'repair_rma', label: 'Repair / RMA' },
                    { value: 'disposal_recycle', label: 'Disposal / recycle' },
                  ]}
                />
              </div>
              <button className="button button-primary" type="submit" disabled={loading}>
                {loading ? 'Planning...' : 'Generate policy plan'}
              </button>
            </form>
          )}
        </section>
      )}

      {step === 'sanitize' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Sanitization execution</h3>
              <p className="muted-text">Execution remains behind human approval and matching device ID and node confirmations.</p>
            </div>
            <span className="status-pill">Non-destructive modes only</span>
          </div>
          {bundle.policy_decision && <ResultCard title="Policy recommendation" data={bundle.policy_decision} />}
          {latestJob?.execution_status === 'blocked' && <ResultCard title="Most recent blocked attempt" data={latestJob} />}
          <form onSubmit={handleSanitization} className="workflow-form">
            <div className="workflow-form-grid">
              <Field id="san-operator" label="Operator" value={form.operator} onChange={(event) => updateField('operator', event.target.value)} required maxLength={120} />
              <Field id="san-approver" label="Approver" value={form.approver} onChange={(event) => updateField('approver', event.target.value)} required maxLength={120} />
              <SelectField
                id="san-mode"
                label="Execution mode"
                value={form.execution_mode}
                onChange={(event) => updateField('execution_mode', event.target.value)}
                options={[
                  { value: 'dry_run', label: 'Dry run (no disk writes)' },
                  { value: 'simulated_adapter', label: 'Simulated adapter (no disk writes)' },
                ]}
              />
              <Field id="san-confirm-device" label={`Confirm device ID: ${device?.device_id || bundle.case.device_id}`} value={form.confirmed_device_id} onChange={(event) => updateField('confirmed_device_id', event.target.value)} required autoComplete="off" />
              <Field id="san-confirm-node" label={`Confirm device node: ${device?.name || 'Unavailable'}`} value={form.confirmed_device_node} onChange={(event) => updateField('confirmed_device_node', event.target.value)} required autoComplete="off" />
              <Field id="san-approval-notes" label="Approval notes" value={form.approval_notes} onChange={(event) => updateField('approval_notes', event.target.value)} maxLength={2000} />
            </div>
            <label className="workflow-check">
              <input type="checkbox" checked={form.approved} onChange={(event) => updateField('approved', event.target.checked)} />
              I confirm this non-destructive run is authorized by the approver named above.
            </label>
            {!targetConfirmationMatches && (
              <p className="workflow-help">Enter the exact device ID and node shown above to enable execution.</p>
            )}
            <button className="button button-primary" type="submit" disabled={loading || !sanitizationReady}>
              {loading ? 'Executing...' : 'Run approved sanitization step'}
            </button>
          </form>
        </section>
      )}

      {step === 'verify' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Verification</h3>
              <p className="muted-text">Dry-run and simulated jobs are recorded as unknown verification, not proof of erasure.</p>
            </div>
          </div>
          <ResultCard title="Latest sanitization job" data={latestJob} />
          {latestVerification && <ResultCard title="Latest verification" data={latestVerification} />}
          <form onSubmit={handleVerification} className="workflow-form">
            <div className="workflow-form-grid">
              <SelectField
                id="verification-procedure"
                label="Verification procedure"
                value={form.verification_procedure}
                onChange={(event) => updateField('verification_procedure', event.target.value)}
                options={[
                  { value: 'full_readback_zero_check', label: 'Full readback zero check' },
                  { value: 'sample_sector_entropy_check', label: 'Sample sector entropy check' },
                  { value: 'smart_sanitize_status_check', label: 'SMART sanitize status check' },
                ]}
              />
              <Field id="verification-actor" label="Verified by" value={form.verified_by} onChange={(event) => updateField('verified_by', event.target.value)} required maxLength={120} />
              <Field id="verification-coverage" label="Coverage (0-100%, optional)" type="number" min="0" max="100" step="0.1" value={form.verification_coverage_pct} onChange={(event) => updateField('verification_coverage_pct', event.target.value)} />
            </div>
            <button className="button button-primary" type="submit" disabled={loading || !latestJob}>
              {loading ? 'Verifying...' : 'Record verification'}
            </button>
          </form>
        </section>
      )}

      {step === 'forensics' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Forensic evidence acquisition</h3>
              <p className="muted-text">An optional source path is resolved on the backend host; leave it blank to record a traceable manifest.</p>
            </div>
          </div>
          {latestEvidence && <ResultCard title="Latest evidence record" data={latestEvidence} />}
          {bundle.evidence_quality && <ResultCard title="Evidence quality gates" data={bundle.evidence_quality} />}
          <form onSubmit={handleForensics} className="workflow-form">
            <div className="workflow-form-grid">
              <Field id="evidence-source" label="Evidence source path (optional)" value={form.source_path} onChange={(event) => updateField('source_path', event.target.value)} placeholder="Path on the backend host" />
              <SelectField
                id="evidence-scope"
                label="Acquisition scope"
                value={form.acquisition_scope}
                onChange={(event) => updateField('acquisition_scope', event.target.value)}
                options={[
                  { value: 'physical', label: 'Physical' },
                  { value: 'logical', label: 'Logical' },
                  { value: 'targeted_sample', label: 'Targeted sample' },
                ]}
              />
              <Field id="evidence-coverage" label="Coverage (%)" type="number" min="0" max="100" step="0.1" value={form.evidence_coverage_pct} onChange={(event) => updateField('evidence_coverage_pct', event.target.value)} required />
              <Field id="evidence-hash" label="Expected SHA-256 (optional)" value={form.expected_sha256} onChange={(event) => updateField('expected_sha256', event.target.value)} pattern="[a-fA-F0-9]{64}" maxLength={64} />
              <Field id="evidence-actor" label="Acquired by" value={form.acquired_by} onChange={(event) => updateField('acquired_by', event.target.value)} required maxLength={120} />
            </div>
            <button className="button button-primary" type="submit" disabled={loading}>
              {loading ? 'Acquiring...' : 'Acquire evidence and evaluate quality'}
            </button>
          </form>
        </section>
      )}

      {step === 'risk' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Recovery risk assessment</h3>
              <p className="muted-text">Assessment applies evidence-quality gates and may abstain when evidence is insufficient.</p>
            </div>
          </div>
          {bundle.evidence_quality && <ResultCard title="Evidence quality gates" data={bundle.evidence_quality} />}
          {bundle.risk_assessment && <ResultCard title="Latest risk assessment" data={bundle.risk_assessment} />}
          <form onSubmit={handleRiskAssessment} className="workflow-form">
            <div className="workflow-form-grid">
              <Field
                id="risk-threshold"
                label="Abstention confidence threshold (0.25-0.95)"
                type="number"
                min="0.25"
                max="0.95"
                step="0.01"
                value={form.abstention_confidence_threshold}
                onChange={(event) => updateField('abstention_confidence_threshold', event.target.value)}
                required
              />
            </div>
            <button className="button button-primary" type="submit" disabled={loading || !latestEvidence}>
              {loading ? 'Assessing...' : 'Run risk assessment'}
            </button>
          </form>
        </section>
      )}

      {step === 'certificate' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Governance certificate</h3>
              <p className="muted-text">Issue a traceable record for the current case bundle.</p>
            </div>
            <span className="status-pill">{bundle.certificate ? 'Issued' : 'Not issued'}</span>
          </div>
          {bundle.risk_assessment && <ResultCard title="Risk assessment" data={bundle.risk_assessment} />}
          {bundle.certificate ? (
            <>
              <div className="workflow-certificate">
                <strong>{bundle.certificate.certificate_id}</strong>
                <span>Snapshot SHA-256: {bundle.certificate.snapshot_hash}</span>
                <span>Issued: {bundle.certificate.issued_at || 'Time unavailable'}</span>
              </div>
              <ResultCard title="Certificate details" data={bundle.certificate} />
              {bundle.audit_events?.length > 0 && <ResultCard title="Case audit trail" data={bundle.audit_events} />}
            </>
          ) : (
            <form onSubmit={handleCertificate} className="workflow-form">
              <Field id="certificate-issuer" label="Issued by" value={form.issued_by} onChange={(event) => updateField('issued_by', event.target.value)} required maxLength={120} />
              <button className="button button-primary" type="submit" disabled={loading}>
                {loading ? 'Issuing...' : 'Issue certificate'}
              </button>
            </form>
          )}
        </section>
      )}

      {bundle?.case && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Automate remaining workflow</h3>
              <p className="muted-text">
                Completes missing stages in order using a non-destructive dry run, verification,
                evidence manifest, risk assessment, and certificate.
              </p>
            </div>
            <span className="status-pill">Human approval required</span>
          </div>
          <p className="workflow-help">
            Dry-run verification is recorded as unknown, and risk assessment may abstain.
            The certificate preserves those limitations; no disk writes are performed.
          </p>
          <div className="workflow-form-grid">
            <Field
              id="automation-operator"
              label="Operator"
              value={automationApproval.operator}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, operator: event.target.value }))}
              required
              maxLength={120}
            />
            <Field
              id="automation-approver"
              label="Approver"
              value={automationApproval.approver}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, approver: event.target.value }))}
              required
              maxLength={120}
            />
            <Field
              id="automation-confirm-device"
              label={`Type device ID exactly: ${device?.device_id || bundle.case.device_id}`}
              value={automationApproval.confirmed_device_id}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, confirmed_device_id: event.target.value }))}
              required
              autoComplete="off"
            />
            <Field
              id="automation-confirm-node"
              label={`Type device node exactly: ${device?.name || 'Unavailable'}`}
              value={automationApproval.confirmed_device_node}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, confirmed_device_node: event.target.value }))}
              required
              autoComplete="off"
            />
            <Field
              id="automation-approval-notes"
              label="Approval notes"
              value={automationApproval.approval_notes}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, approval_notes: event.target.value }))}
              maxLength={2000}
            />
          </div>
          <label className="workflow-check">
            <input
              type="checkbox"
              checked={automationApproval.approved}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, approved: event.target.checked }))}
            />
            I approve this automated, non-destructive dry-run workflow for the confirmed device.
          </label>
          {!automationTargetMatches && (
            <p className="workflow-help">Exact device ID and device-node confirmation are required.</p>
          )}
          {automationStatus && <p className="workflow-automation-status" role="status">{automationStatus}</p>}
          <button
            type="button"
            className="button button-primary"
            onClick={handleAutomateWorkflow}
            disabled={loading || !automationReady}
          >
            {loading ? automationStatus || 'Running workflow...' : bundle.certificate ? 'Workflow already certified' : 'Run remaining workflow automatically'}
          </button>
        </section>
      )}
    </section>
  );
}
