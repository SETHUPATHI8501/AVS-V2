import React, { useEffect, useState } from 'react';
import deviceService from '../services/deviceService';
import workflowService from '../services/workflowService';
import CertificateDownloadButton from './CertificateDownloadButton';

const STEPS = [
  { key: 'create', label: 'Create case' },
  { key: 'policy', label: 'Policy plan' },
  { key: 'sanitize', label: 'Sanitization' },
  { key: 'verify', label: 'Verification' },
  { key: 'forensics', label: 'Forensic evidence' },
  { key: 'risk', label: 'Risk assessment' },
  { key: 'certificate', label: 'Certificate' },
];

const FORENSIC_TOOL_GUIDES = [
  {
    name: 'PhotoRec',
    description: 'File-carving recovery utility. Save recovered files to separate media.',
    href: 'https://www.cgsecurity.org/wiki/PhotoRec',
  },
  {
    name: 'TestDisk',
    description: 'Partition and filesystem recovery utilities. Work from a copy to protect the source.',
    href: 'https://www.cgsecurity.org/wiki/TestDisk',
  },
  {
    name: 'Autopsy',
    description: 'Graphical digital-forensics platform for examining disk images.',
    href: 'https://www.autopsy.com/',
  },
  {
    name: 'The Sleuth Kit',
    description: 'Command-line tools for filesystem and disk-image analysis.',
    href: 'https://www.sleuthkit.org/',
  },
];

const INITIAL_FORM = {
  title: 'ASVRF Safe Simulation Demo',
  owner: 'forensic-operator',
  purpose: 'Media sanitization & recovery risk assessment',
  data_sensitivity: 'high',
  disposition: 'external_transfer',
  encryption_status: 'none',
  device_id: '',
  policy_sensitivity: '',
  policy_disposition: '',
  approver: '',
  approver_password: '',
  approved: false,
  approval_notes: '',
  confirmed_device_id: '',
  confirmed_device_node: '',
  confirmed_device_serial: '',
  erase_confirmation: '',
  acknowledge_data_loss: false,
  execution_mode: 'dry_run',
  verification_procedure: 'full_readback_zero_check',
  acquisition_scope: 'physical',
  source_path: '',
  verification_coverage_pct: '100',
  evidence_coverage_pct: '0',
  expected_sha256: '',
  abstention_confidence_threshold: '0.60',
};

const INITIAL_AUTOMATION_APPROVAL = {
  approver: '',
  approver_password: '',
  approved: false,
  confirmed_device_id: '',
  confirmed_device_node: '',
  approval_notes: '',
};

function messageFrom(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (detail) return JSON.stringify(detail);
  if (typeof error?.message === 'string') return error.message;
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
          <option key={option.value} value={option.value} disabled={option.disabled}>
            {option.label}
          </option>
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

export default function CaseWorkflow({ role, actor }) {
  const [form, setForm] = useState(() => ({
    ...INITIAL_FORM,
  }));
  const [devices, setDevices] = useState([]);
  const [physicalStatus, setPhysicalStatus] = useState({
    enabled: false,
    message: 'Checking host sanitizer configuration.',
  });
  const [cases, setCases] = useState([]);
  const [bundle, setBundle] = useState(null);
  const [step, setStep] = useState('create');
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [automationApproval, setAutomationApproval] = useState(() => ({
    ...INITIAL_AUTOMATION_APPROVAL,
  }));
  const [automationStatus, setAutomationStatus] = useState('');
  const [demoAuthorized, setDemoAuthorized] = useState(false);

  const caseId = bundle?.case?.case_id || '';
  const device = bundle?.device;
  const selectedFormDevice = devices.find((item) => item.device_id === form.device_id);
  const demoDevice = selectedFormDevice?.discovery_source === 'mock' ? selectedFormDevice : null;
  const latestJob = firstOrNull(bundle?.sanitization_jobs);
  const latestVerification = firstOrNull(bundle?.verifications);
  const latestEvidence = firstOrNull(bundle?.evidence_items);
  const unmarkedManifestRecord = Boolean(bundle?.evidence_items?.some((item) => (
    String(item.source_path || '').startsWith('evidence://') &&
    (
      item.tool_name !== 'asvrf-simulated-manifest' ||
      item.hash_verified !== false ||
      Number(item.coverage_pct) !== 0
    )
  )));
  const currentStepIndex = STEPS.findIndex((item) => item.key === step);
  const canCreateCase = role === 'admin' || role === 'operator';
  const canPlanPolicy = canCreateCase || role === 'approver';
  const canSanitize = canCreateCase;
  const canVerify = role === 'admin' || role === 'approver';
  const canAcquireEvidence = canCreateCase;
  const canAssessRisk = canCreateCase;
  const canIssueCertificate = role === 'admin' || role === 'approver';
  const canAutomateWorkflow = role === 'admin';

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
        const loadedDevices = Array.isArray(deviceResult.value) ? deviceResult.value : [];
        setDevices(loadedDevices);
        const firstMockDevice = loadedDevices.find((item) => item.discovery_source === 'mock');
        if (firstMockDevice) {
          setForm((current) => current.device_id
            ? current
            : { ...current, device_id: firstMockDevice.device_id });
        }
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

  useEffect(() => {
    if (step !== 'sanitize' || !canSanitize) return undefined;
    let cancelled = false;
    deviceService.getPhysicalSanitizationStatus()
      .then((status) => {
        if (!cancelled) setPhysicalStatus(status);
      })
      .catch((requestError) => {
        if (!cancelled) {
          setPhysicalStatus({
            enabled: false,
            message: messageFrom(requestError, 'Unable to verify host sanitizer configuration.'),
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [step, canSanitize]);

  function updateField(name, value) {
    setForm((current) => ({ ...current, [name]: value }));
  }

  async function refreshDevices() {
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const result = await deviceService.scanDevices({ use_mock: false });
      const scannedDevices = Array.isArray(result.devices) ? result.devices : [];
      const scannedIds = new Set(scannedDevices.map((item) => item.device_id));
      setDevices((current) => [
        ...current.filter(
          (item) => ['mock', 'client_local_agent'].includes(item.discovery_source)
            && !scannedIds.has(item.device_id),
        ),
        ...scannedDevices,
      ]);
      setNotice(result.message || `Detected ${result.count || 0} connected storage device(s).`);
    } catch (requestError) {
      setError(messageFrom(requestError, 'Unable to scan for storage devices.'));
    } finally {
      setLoading(false);
    }
  }

  async function loadDemoDevice() {
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const result = await deviceService.scanDevices({ use_mock: true });
      const mockDevices = Array.isArray(result.devices)
        ? result.devices.filter((item) => item.discovery_source === 'mock')
        : [];
      if (!mockDevices.length) {
        setError('The backend did not return a mock device for the safe demo.');
        return;
      }

      const mockIds = new Set(mockDevices.map((item) => item.device_id));
      setDevices((current) => [
        ...mockDevices,
        ...current.filter((item) => !mockIds.has(item.device_id)),
      ]);
      setForm((current) => ({
        ...current,
        device_id: mockDevices.some((item) => item.device_id === current.device_id)
          ? current.device_id
          : mockDevices[0].device_id,
      }));
      setNotice('Mock device records loaded. These devices are simulated and do not represent connected hardware.');
    } catch (requestError) {
      setError(messageFrom(requestError, 'Unable to load a mock device for the safe demo.'));
    } finally {
      setLoading(false);
    }
  }

  async function selectCase(selectedCaseId) {
    setError('');
    setNotice('');
    setAutomationStatus('');
    setAutomationApproval({ ...INITIAL_AUTOMATION_APPROVAL });
    updateField('approver_password', '');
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
    setDemoAuthorized(false);
    const firstMockDevice = devices.find((item) => item.discovery_source === 'mock');
    setForm({
      ...INITIAL_FORM,
      device_id: firstMockDevice?.device_id || '',
    });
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

  async function handleRunFullDemo() {
    if (!demoDevice || !demoAuthorized) return;
    updateField('approver_password', '');
    setLoading(true);
    setError('');
    setNotice('');
    setAutomationStatus('Creating a demo case...');
    let createdCase = null;

    async function runDemoStage(label, action, nextStep) {
      setAutomationStatus(`${label}...`);
      await action();
      const updatedBundle = await workflowService.getCaseBundle(createdCase.case_id);
      setBundle(updatedBundle);
      setStep(nextStep);
      return updatedBundle;
    }

    try {
      createdCase = await workflowService.createCase({
        title: form.title.trim(),
        owner: form.owner.trim(),
        purpose: form.purpose.trim(),
        data_sensitivity: form.data_sensitivity,
        disposition: form.disposition,
        encryption_status: form.encryption_status,
        device_id: demoDevice.device_id,
      });
      setCases((current) => [createdCase, ...current.filter((item) => item.case_id !== createdCase.case_id)]);
      let currentBundle = await workflowService.getCaseBundle(createdCase.case_id);
      setBundle(currentBundle);
      setStep('policy');

      currentBundle = await runDemoStage(
        'Planning policy',
        () => workflowService.planPolicy({
          case_id: createdCase.case_id,
          reviewer: actor,
        }),
        'sanitize'
      );
      currentBundle = await runDemoStage(
        'Simulating sanitization without disk writes',
        () => workflowService.executeSanitization({
          case_id: createdCase.case_id,
          operator: actor,
          approver: form.approver.trim(),
          approver_password: form.approver_password,
          approved: true,
          approval_notes: 'User-authorized demonstration only; simulated adapter; no device writes.',
          confirmed_device_id: demoDevice.device_id,
          confirmed_device_node: demoDevice.name,
          execution_mode: 'simulated_adapter',
        }),
        'verify'
      );

      const demoJob = firstOrNull(currentBundle.sanitization_jobs);
      currentBundle = await runDemoStage(
        'Recording verification limitations',
        () => workflowService.verifySanitization({
          case_id: createdCase.case_id,
          job_id: demoJob?.job_id,
          verification_procedure: 'full_readback_zero_check',
          verified_by: actor,
          simulate_outcome: 'unknown',
          coverage_pct: 0,
        }),
        'forensics'
      );
      currentBundle = await runDemoStage(
        'Recording a manifest-only forensic demo',
        () => workflowService.acquireForensics({
          case_id: createdCase.case_id,
          device_id: demoDevice.device_id,
          acquisition_scope: 'targeted_sample',
          coverage_pct: 0,
          acquired_by: actor,
        }),
        'risk'
      );
      const simulatedEvidence = firstOrNull(currentBundle.evidence_items);
      if (
        !simulatedEvidence ||
        simulatedEvidence.tool_name !== 'asvrf-simulated-manifest' ||
        simulatedEvidence.hash_verified !== false ||
        Number(simulatedEvidence.coverage_pct) !== 0
      ) {
        throw new Error(
          'The active backend did not mark the generated evidence as a simulated manifest. ' +
          'Certificate issuance was stopped; restart the backend from the updated source and rerun.'
        );
      }

      currentBundle = await runDemoStage(
        'Assessing risk',
        () => workflowService.assessRisk({
          case_id: createdCase.case_id,
          abstention_confidence_threshold: 0.6,
        }),
        'certificate'
      );
      currentBundle = await runDemoStage(
        'Issuing the final certificate',
        () => workflowService.issueCertificate(createdCase.case_id),
        'certificate'
      );

      const certificateId = currentBundle.certificate?.certificate_id;
      setAutomationStatus(
        certificateId
          ? `Simulation complete. Certificate ${certificateId} was issued.`
          : 'Simulation completed, but the certificate was not returned.'
      );
      setNotice(
        'Safe demo complete: sanitization was simulated, verification remains unknown, and the evidence is manifest-only.'
      );
      setDemoAuthorized(false);
    } catch (requestError) {
      setAutomationStatus('Simulation stopped; completed stages remain saved.');
      setError(messageFrom(requestError, 'Unable to complete the simulated case workflow.'));
      if (createdCase) {
        try {
          const updatedBundle = await workflowService.getCaseBundle(createdCase.case_id);
          setBundle(updatedBundle);
          setStep(stepForBundle(updatedBundle));
        } catch (refreshError) {
          setError(
            `${messageFrom(requestError, 'Simulated workflow failed.')} ` +
            `Unable to refresh case progress: ${messageFrom(refreshError, 'request failed')}`
          );
        }
      }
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
    const payload = { case_id: caseId, reviewer: actor };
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
    const approverPassword = form.approver_password;
    updateField('approver_password', '');
    return runStage(
      () => workflowService.executeSanitization({
        case_id: caseId,
        operator: actor,
        approver: form.approver.trim(),
        approver_password: approverPassword,
        approved: form.approved,
        approval_notes: form.approval_notes.trim(),
        confirmed_device_id: form.confirmed_device_id.trim(),
        confirmed_device_node: form.confirmed_device_node.trim(),
        confirmed_device_serial: form.confirmed_device_serial.trim(),
        erase_confirmation: form.erase_confirmation.trim(),
        acknowledge_data_loss: form.acknowledge_data_loss,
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
      verified_by: actor,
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
      acquired_by: actor,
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
      const certificate = await workflowService.issueCertificate(caseId);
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
    const approverPassword = automationApproval.approver_password;
    setAutomationApproval((current) => ({ ...current, approver_password: '' }));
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
            reviewer: actor,
          })
        );
      }

      const currentJob = firstOrNull(currentBundle.sanitization_jobs);
      if (!currentJob || currentJob.execution_status === 'blocked') {
        currentBundle = await runAction(
          'Running approved dry-run sanitization',
          () => workflowService.executeSanitization({
            case_id: caseId,
            operator: actor,
            approver: automationApproval.approver.trim(),
            approver_password: approverPassword,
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
            verified_by: actor,
          })
        );
      }

      if (!currentBundle.evidence_items?.length) {
        currentBundle = await runAction(
          'Recording forensic evidence manifest',
          () => workflowService.acquireForensics({
            case_id: caseId,
            device_id: currentBundle.case.device_id,
            acquisition_scope: 'targeted_sample',
            coverage_pct: 0,
            acquired_by: actor,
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
          () => workflowService.issueCertificate(caseId)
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
    actor.trim() &&
    form.approver.trim() &&
    form.approver_password &&
    targetConfirmationMatches &&
    (
      form.execution_mode !== 'physical' ||
      (
        physicalStatus.enabled &&
        device?.discovery_source !== 'client_local_agent' &&
        Boolean(device?.serial_number) &&
        String(device.serial_number).toLowerCase() !== 'unknown' &&
        form.confirmed_device_serial.trim() === String(device?.serial_number || '') &&
        form.erase_confirmation.trim() === `ERASE ${device?.device_id || ''}` &&
        form.acknowledge_data_loss
      )
    )
  );
  const automationTargetMatches = Boolean(
    device &&
    automationApproval.confirmed_device_id.trim() === device.device_id &&
    automationApproval.confirmed_device_node.trim() === device.name
  );
  const automationReady = Boolean(
    automationApproval.approved &&
    actor.trim() &&
    automationApproval.approver.trim() &&
    automationApproval.approver_password &&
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
          {canCreateCase && (
            <button type="button" className="button button-secondary workflow-action-button workspace-utility-button" onClick={startNewCase} disabled={loading || initialLoading}>
              New case
            </button>
          )}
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
              {canCreateCase && <option value="">Create a new case</option>}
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

      <section className="workspace-panel" aria-labelledby="recovery-guidance-heading">
        <div className="panel-heading">
          <div>
            <h3 id="recovery-guidance-heading">Forensic tools &amp; recovery guides</h3>
            <p className="muted-text">
              Stop using the source device to avoid overwriting recoverable data. Preserve a verified image first when evidence matters, and recover to separate media. These external tools are references only; this application does not run or validate them.
            </p>
          </div>
        </div>
        <div className="forensic-tool-grid">
          {FORENSIC_TOOL_GUIDES.map((tool) => (
            <article className="forensic-tool-card" key={tool.name}>
              <div>
                <h4>{tool.name}</h4>
                <p className="muted-text">{tool.description}</p>
              </div>
              <a
                className="button button-ghost"
                href={tool.href}
                target="_blank"
                rel="noopener noreferrer"
              >
                Official guide
              </a>
            </article>
          ))}
        </div>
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

      {step === 'create' && !canCreateCase && (
        <section className="workspace-panel">
          <h3>No case selected</h3>
          <p className="muted-text">Your role can review and approve existing cases but cannot create a new case. Select an existing case above or ask an operator to register one.</p>
        </section>
      )}

      {step === 'create' && canCreateCase && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Create a sanitization case</h3>
              <p className="muted-text">Start with the prefilled case details or choose a registered device.</p>
            </div>
            <div className="workflow-header-actions">
              <button type="button" className="button button-secondary workflow-action-button workflow-click-transparent" onClick={loadDemoDevice} disabled={loading}>
                Load mock device
              </button>
              <button type="button" className="button button-secondary workflow-action-button workflow-click-transparent" onClick={refreshDevices} disabled={loading}>
                {loading ? 'Scanning...' : 'Scan connected devices'}
              </button>
            </div>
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
                    label: `${item.device_id} · ${item.model || item.name} · ${item.capacity || 'Capacity unknown'} · ${item.discovery_source === 'mock' ? 'Mock' : item.discovery_source === 'windows_powershell' ? 'Live Windows' : item.discovery_source === 'lsblk' ? 'Live Linux' : item.discovery_source === 'client_local_agent' ? 'Client-reported USB' : 'Unknown source'}`,
                  })),
                ]}
              />
              <Field id="case-owner" label="Case owner (record metadata)" value={form.owner} onChange={(event) => updateField('owner', event.target.value)} required maxLength={120} />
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
            {role === 'admin' && <div className="workflow-demo-panel">
              <h4>Run a complete simulated case</h4>
              <p className="muted-text">
                Uses a mock device only. Sanitization performs no disk writes; verification is recorded as unknown;
                forensic evidence is a generated manifest, not a device acquisition.
              </p>
              <label className="workflow-check">
                <input
                  type="checkbox"
                  checked={demoAuthorized}
                  onChange={(event) => setDemoAuthorized(event.target.checked)}
                  disabled={loading || !demoDevice}
                />
                I authorize creating a demo case and running its simulated workflow.
              </label>
              {!demoDevice && (
                <p className="workflow-help">Select or load a mock device to enable the safe simulation.</p>
              )}
              <div className="workflow-form-grid">
                <Field
                  id="demo-approver"
                  label="Approver account"
                  value={form.approver}
                  onChange={(event) => updateField('approver', event.target.value)}
                />
                <Field
                  id="demo-approver-password"
                  label="Approver password"
                  value={form.approver_password}
                  onChange={(event) => updateField('approver_password', event.target.value)}
                  type="password"
                  autoComplete="current-password"
                />
              </div>
              {automationStatus && (
                <p
                  className={unmarkedManifestRecord ? 'module-error' : 'workflow-automation-status'}
                  role="status"
                >
                  {unmarkedManifestRecord
                    ? 'Demo only: no media was read, and sanitization was not verified.'
                    : automationStatus}
                </p>
              )}
              <button
                type="button"
                className="button button-secondary workflow-action-button workflow-click-transparent"
                onClick={handleRunFullDemo}
                disabled={
                  loading ||
                  !demoDevice ||
                  !demoAuthorized ||
                  !form.title.trim() ||
                  !form.owner.trim() ||
                  !form.purpose.trim() ||
                  !form.approver.trim() ||
                  !form.approver_password
                }
              >
                {loading ? automationStatus || 'Running simulation...' : 'Create case, run all modules & issue certificate'}
              </button>
            </div>}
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
          ) : canPlanPolicy ? (
            <form onSubmit={handlePolicyPlan} className="workflow-form">
              <div className="workflow-form-grid">
                <Field id="policy-reviewer" label="Reviewer account" value={actor} readOnly />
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
          ) : <p className="muted-text">Policy planning requires an operator, approver, or administrator account.</p>}
        </section>
      )}

      {step === 'sanitize' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Sanitization execution</h3>
              <p className="muted-text">Physical erasure is irreversible. The host agent re-identifies the target and rejects unsupported devices; command completion is not independent proof of sanitization.</p>
            </div>
            <span className="status-pill">{physicalStatus.enabled ? 'Host agent configured' : 'Physical mode disabled'}</span>
          </div>
          <p className="workflow-help" role="status">{physicalStatus.message}</p>
          {bundle.policy_decision && <ResultCard title="Policy recommendation" data={bundle.policy_decision} />}
          {latestJob?.execution_status === 'blocked' && <ResultCard title="Most recent blocked attempt" data={latestJob} />}
          {canSanitize ? <form onSubmit={handleSanitization} className="workflow-form">
            <div className="workflow-form-grid">
              <Field id="san-operator" label="Operator account" value={actor} readOnly />
              <Field id="san-approver" label="Approver" value={form.approver} onChange={(event) => updateField('approver', event.target.value)} required maxLength={120} />
              <Field id="san-approver-password" label="Approver password" value={form.approver_password} onChange={(event) => updateField('approver_password', event.target.value)} required type="password" autoComplete="current-password" />
              <SelectField
                id="san-mode"
                label="Execution mode"
                value={form.execution_mode}
                onChange={(event) => updateField('execution_mode', event.target.value)}
                options={[
                  { value: 'dry_run', label: 'Dry run (no disk writes)' },
                  { value: 'simulated_adapter', label: 'Simulated adapter (no disk writes)' },
                  {
                    value: 'physical',
                    label: device?.discovery_source === 'client_local_agent'
                      ? 'Physical erasure (client-reported device unsupported)'
                      : physicalStatus.enabled ? 'Physical erasure (irreversible)' : 'Physical erasure (host agent unavailable)',
                    disabled: !physicalStatus.enabled || device?.discovery_source === 'client_local_agent',
                  },
                ]}
              />
              <Field id="san-confirm-device" label={`Confirm device ID: ${device?.device_id || bundle.case.device_id}`} value={form.confirmed_device_id} onChange={(event) => updateField('confirmed_device_id', event.target.value)} required autoComplete="off" />
              <Field id="san-confirm-node" label={`Confirm device node: ${device?.name || 'Unavailable'}`} value={form.confirmed_device_node} onChange={(event) => updateField('confirmed_device_node', event.target.value)} required autoComplete="off" />
              <Field id="san-approval-notes" label="Approval notes" value={form.approval_notes} onChange={(event) => updateField('approval_notes', event.target.value)} maxLength={2000} />
              {form.execution_mode === 'physical' && (
                <>
                  <Field
                    id="san-confirm-serial"
                    label="Confirm hardware serial"
                    value={form.confirmed_device_serial}
                    onChange={(event) => updateField('confirmed_device_serial', event.target.value)}
                    required
                    autoComplete="off"
                  />
                  <Field
                    id="san-erase-confirmation"
                    label={`Type ERASE ${device?.device_id || ''}`}
                    value={form.erase_confirmation}
                    onChange={(event) => updateField('erase_confirmation', event.target.value)}
                    required
                    autoComplete="off"
                  />
                </>
              )}
            </div>
            {form.execution_mode === 'physical' && (
              <label className="workflow-check">
                <input
                  type="checkbox"
                  checked={form.acknowledge_data_loss}
                  onChange={(event) => updateField('acknowledge_data_loss', event.target.checked)}
                />
                I understand this permanently destroys data on the confirmed device.
              </label>
            )}
            <label className="workflow-check">
              <input type="checkbox" checked={form.approved} onChange={(event) => updateField('approved', event.target.checked)} />
              The separate approver authenticated above and authorizes this {form.execution_mode === 'physical' ? 'irreversible erase' : 'non-destructive run'}.
            </label>
            {!targetConfirmationMatches && (
              <p className="workflow-help">Enter the exact device ID and node shown above to enable execution.</p>
            )}
            <button className="button button-primary" type="submit" disabled={loading || !sanitizationReady}>
              {loading ? 'Executing...' : 'Run approved sanitization step'}
            </button>
          </form> : <p className="muted-text">Only administrators and operators can execute sanitization steps.</p>}
        </section>
      )}

      {step === 'verify' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Verification</h3>
              <p className="muted-text">A completed command is not proof of erasure. Without independent read-back evidence, verification remains unknown.</p>
            </div>
          </div>
          <ResultCard title="Latest sanitization job" data={latestJob} />
          {latestVerification && <ResultCard title="Latest verification" data={latestVerification} />}
          {canVerify ? <form onSubmit={handleVerification} className="workflow-form">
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
              <Field id="verification-actor" label="Verifier account" value={actor} readOnly />
              <Field id="verification-coverage" label="Coverage (0-100%, optional)" type="number" min="0" max="100" step="0.1" value={form.verification_coverage_pct} onChange={(event) => updateField('verification_coverage_pct', event.target.value)} />
            </div>
            <button className="button button-primary" type="submit" disabled={loading || !latestJob}>
              {loading ? 'Verifying...' : 'Record verification'}
            </button>
          </form> : <p className="muted-text">Verification can be recorded only by an administrator or approver.</p>}
        </section>
      )}

      {step === 'forensics' && caseId && (
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h3>Forensic evidence acquisition</h3>
              <p className="muted-text">An optional source path is resolved on the backend host. Without a readable source file, this records a manifest only; no media is read and coverage is zero.</p>
            </div>
          </div>
          {latestEvidence && <ResultCard title="Latest evidence record" data={latestEvidence} />}
          {bundle.evidence_quality && <ResultCard title="Evidence quality gates" data={bundle.evidence_quality} />}
          {canAcquireEvidence ? <form onSubmit={handleForensics} className="workflow-form">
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
              <Field id="evidence-actor" label="Acquisition account" value={actor} readOnly />
            </div>
            <button className="button button-primary" type="submit" disabled={loading}>
              {loading ? 'Acquiring...' : 'Acquire evidence and evaluate quality'}
            </button>
          </form> : <p className="muted-text">Evidence acquisition is limited to administrators and operators.</p>}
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
          {canAssessRisk ? <form onSubmit={handleRiskAssessment} className="workflow-form">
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
          </form> : <p className="muted-text">Risk assessments can be run by administrators and operators.</p>}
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
          {bundle.certificate && unmarkedManifestRecord && (
            <div className="module-error" role="alert">
              Demo only: the evidence is a generated manifest, no media was read, and sanitization was not verified.
            </div>
          )}
          {bundle.risk_assessment && <ResultCard title="Risk assessment" data={bundle.risk_assessment} />}
          {bundle.certificate ? (
            <>
              <div className="workflow-certificate">
                <strong>{bundle.certificate.certificate_id}</strong>
                <span>Snapshot SHA-256: {bundle.certificate.snapshot_hash}</span>
                <span>Issued: {bundle.certificate.issued_at || 'Time unavailable'}</span>
              </div>
              <CertificateDownloadButton certificate={bundle.certificate} caseBundle={bundle} />
              {bundle.audit_events?.length > 0 && <ResultCard title="Case audit trail" data={bundle.audit_events} />}
            </>
          ) : canIssueCertificate ? (
            <form onSubmit={handleCertificate} className="workflow-form">
              <button className="button button-primary" type="submit" disabled={loading}>
                {loading ? 'Issuing...' : 'Issue certificate'}
              </button>
            </form>
          ) : <p className="muted-text">Certificate issuance requires an administrator or approver account.</p>}
        </section>
      )}

      {canAutomateWorkflow && bundle?.case && (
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
            <Field id="automation-operator" label="Operator account" value={actor} readOnly />
            <Field
              id="automation-approver"
              label="Approver"
              value={automationApproval.approver}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, approver: event.target.value }))}
              required
              maxLength={120}
            />
            <Field
              id="automation-approver-password"
              label="Approver password"
              value={automationApproval.approver_password}
              onChange={(event) => setAutomationApproval((current) => ({ ...current, approver_password: event.target.value }))}
              type="password"
              autoComplete="current-password"
              required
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
          {automationStatus && (
            <p
              className={unmarkedManifestRecord ? 'module-error' : 'workflow-automation-status'}
              role="status"
            >
              {unmarkedManifestRecord
                ? 'Demo only: no media was read, and sanitization was not verified.'
                : automationStatus}
            </p>
          )}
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
