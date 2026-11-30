import React, { useState, useEffect, useCallback } from 'react';
import workflowService from '../services/workflowService';

const panelStyle = {
  background: 'rgba(15, 23, 42, 0.72)',
  border: '1px solid rgba(148, 163, 184, 0.18)',
  borderRadius: 20,
  padding: 24,
  boxShadow: '0 20px 60px rgba(0, 0, 0, 0.35)',
  backdropFilter: 'blur(12px)',
  marginBottom: 20,
};

const stepBadge = (status) => ({
  display: 'inline-block',
  padding: '4px 12px',
  borderRadius: 999,
  fontSize: 12,
  fontWeight: 700,
  letterSpacing: '0.08em',
  textTransform: 'uppercase',
  background: status === 'completed' ? '#065f46' : status === 'active' ? '#1e3a5f' : status === 'error' ? '#7f1d1d' : '#1e293b',
  color: status === 'completed' ? '#34d399' : status === 'active' ? '#38bdf8' : status === 'error' ? '#fca5a5' : '#94a3b8',
});

const btnStyle = (disabled) => ({
  border: 'none', borderRadius: 999, padding: '10px 20px',
  background: disabled ? '#334155' : '#38bdf8', color: '#020617',
  fontWeight: 700, cursor: disabled ? 'not-allowed' : 'pointer', fontSize: '0.9rem',
});

const inputStyle = {
  borderRadius: 12, border: '1px solid rgba(148, 163, 184, 0.28)',
  background: 'rgba(15, 23, 42, 0.9)', color: '#e2e8f0', padding: '10px 14px', width: '100%',
};

const STEPS = [
  { key: 'create', label: '1. Create Case', icon: '📂' },
  { key: 'policy', label: '2. Policy Plan', icon: '📋' },
  { key: 'sanitize', label: '3. Execute Sanitization', icon: '🧹' },
  { key: 'verify', label: '4. Verify', icon: '✅' },
  { key: 'forensics', label: '5. Forensic Acquisition', icon: '🔬' },
  { key: 'risk', label: '6. Risk Assessment', icon: '⚠️' },
  { key: 'certificate', label: '7. Issue Certificate', icon: '📜' },
];

export default function CaseWorkflow() {
  const [step, setStep] = useState('create');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [caseData, setCaseData] = useState(null);
  const [policyResult, setPolicyResult] = useState(null);
  const [sanitizeResult, setSanitizeResult] = useState(null);
  const [verifyResult, setVerifyResult] = useState(null);
  const [forensicResult, setForensicResult] = useState(null);
  const [riskResult, setRiskResult] = useState(null);
  const [certResult, setCertResult] = useState(null);
  const [auditEvents, setAuditEvents] = useState([]);

  const [form, setForm] = useState({
    case_name: '', device_id: '', data_sensitivity: 'moderate',
    disposition: 'external_transfer', encryption_status: 'none',
    approval_code: 'APPROVE', target_confirmation: '', execution_mode: 'simulated',
  });

  const handleField = (field, value) => setForm(prev => ({ ...prev, [field]: value }));

  const stepStatus = useCallback((key) => {
    const order = STEPS.map(s => s.key);
    const currentIdx = order.indexOf(step);
    const keyIdx = order.indexOf(key);
    if (keyIdx < currentIdx) return 'completed';
    if (keyIdx === currentIdx) return 'active';
    return 'pending';
  }, [step]);

  async function handleCreateCase() {
    setLoading(true); setError('');
    try {
      const res = await workflowService.createCase({
        case_name: form.case_name, device_id: parseInt(form.device_id) || 1,
        data_sensitivity: form.data_sensitivity, disposition: form.disposition,
        encryption_status: form.encryption_status,
      });
      setCaseData(res);
      setStep('policy');
    } catch (e) { setError(e?.response?.data?.detail || 'Failed to create case'); }
    setLoading(false);
  }

  async function handlePolicyPlan() {
    setLoading(true); setError('');
    try {
      const res = await workflowService.planPolicy({
        case_id: caseData.id, device_id: parseInt(form.device_id) || 1,
        data_sensitivity: form.data_sensitivity, disposition: form.disposition,
        encryption_status: form.encryption_status,
      });
      setPolicyResult(res);
      setStep('sanitize');
    } catch (e) { setError(e?.response?.data?.detail || 'Policy planning failed'); }
    setLoading(false);
  }

  async function handleSanitize() {
    setLoading(true); setError('');
    try {
      const res = await workflowService.executeSanitization({
        case_id: caseData.id, device_id: parseInt(form.device_id) || 1,
        approval_code: form.approval_code,
        target_confirmation: form.target_confirmation || `DEVICE-${form.device_id}`,
        execution_mode: form.execution_mode,
      });
      setSanitizeResult(res);
      setStep('verify');
    } catch (e) { setError(e?.response?.data?.detail || 'Sanitization execution failed'); }
    setLoading(false);
  }

  async function handleVerify() {
    setLoading(true); setError('');
    try {
      const res = await workflowService.verifySanitization({
        case_id: caseData.id, device_id: parseInt(form.device_id) || 1,
      });
      setVerifyResult(res);
      setStep('forensics');
    } catch (e) { setError(e?.response?.data?.detail || 'Verification failed'); }
    setLoading(false);
  }

  async function handleForensics() {
    setLoading(true); setError('');
    try {
      const res = await workflowService.acquireForensics({
        case_id: caseData.id, device_id: parseInt(form.device_id) || 1,
        scope: 'physical',
      });
      setForensicResult(res);
      setStep('risk');
    } catch (e) { setError(e?.response?.data?.detail || 'Forensic acquisition failed'); }
    setLoading(false);
  }

  async function handleRisk() {
    setLoading(true); setError('');
    try {
      const res = await workflowService.assessRisk({ case_id: caseData.id });
      setRiskResult(res);
      setStep('certificate');
    } catch (e) { setError(e?.response?.data?.detail || 'Risk assessment failed'); }
    setLoading(false);
  }

  async function handleCertificate() {
    setLoading(true); setError('');
    try {
      const res = await workflowService.issueCertificate(caseData.id);
      setCertResult(res);
      const events = await workflowService.getAuditEvents(caseData.id);
      setAuditEvents(events);
    } catch (e) { setError(e?.response?.data?.detail || 'Certificate issuance failed'); }
    setLoading(false);
  }

  return (
    <section>
      {/* Step Progress Bar */}
      <div style={{ ...panelStyle, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        {STEPS.map((s, i) => (
          <React.Fragment key={s.key}>
            <span
              style={{ ...stepBadge(stepStatus(s.key)), cursor: stepStatus(s.key) === 'completed' ? 'pointer' : 'default' }}
              onClick={() => stepStatus(s.key) === 'completed' && setStep(s.key)}
            >
              {s.icon} {s.label}
            </span>
            {i < STEPS.length - 1 && <span style={{ color: '#475569' }}>→</span>}
          </React.Fragment>
        ))}
      </div>

      {error && <div style={{ ...panelStyle, background: 'rgba(127, 29, 29, 0.4)', color: '#fca5a5' }}>⚠️ {error}</div>}

      {/* Step 1: Create Case */}
      {step === 'create' && (
        <div style={panelStyle}>
          <h3 style={{ marginTop: 0 }}>📂 Create Sanitization Case</h3>
          <div style={{ display: 'grid', gap: 14, gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
            <label>Case Name<input style={inputStyle} value={form.case_name} onChange={e => handleField('case_name', e.target.value)} placeholder="e.g. Laptop SSD Disposal" /></label>
            <label>Device ID<input style={inputStyle} value={form.device_id} onChange={e => handleField('device_id', e.target.value)} placeholder="1" /></label>
            <label>Data Sensitivity
              <select style={inputStyle} value={form.data_sensitivity} onChange={e => handleField('data_sensitivity', e.target.value)}>
                <option value="low">Low</option><option value="moderate">Moderate</option>
                <option value="high">High</option><option value="restricted">Restricted</option>
              </select>
            </label>
            <label>Disposition
              <select style={inputStyle} value={form.disposition} onChange={e => handleField('disposition', e.target.value)}>
                <option value="internal_reuse">Internal Reuse</option><option value="external_transfer">External Transfer</option>
                <option value="repair_rma">Repair/RMA</option><option value="disposal_recycle">Disposal/Recycle</option>
              </select>
            </label>
            <label>Encryption Status
              <select style={inputStyle} value={form.encryption_status} onChange={e => handleField('encryption_status', e.target.value)}>
                <option value="none">None</option><option value="software_fde">Software FDE</option>
                <option value="hardware_sed">Hardware SED</option>
              </select>
            </label>
          </div>
          <button style={{ ...btnStyle(loading || !form.case_name), marginTop: 16 }} disabled={loading || !form.case_name} onClick={handleCreateCase}>
            {loading ? 'Creating...' : 'Create Case →'}
          </button>
        </div>
      )}

      {/* Step 2: Policy Plan */}
      {step === 'policy' && (
        <div style={panelStyle}>
          <h3 style={{ marginTop: 0 }}>📋 Policy Plan — NIST SP 800-88 Rev. 2</h3>
          {policyResult ? <PolicyDisplay data={policyResult} /> : (
            <button style={btnStyle(loading)} disabled={loading} onClick={handlePolicyPlan}>
              {loading ? 'Planning...' : 'Generate Policy Plan →'}
            </button>
          )}
          {policyResult && <button style={{ ...btnStyle(false), marginTop: 12, background: '#34d399' }} onClick={() => setStep('sanitize')}>Proceed to Sanitization →</button>}
        </div>
      )}

      {/* Step 3: Sanitization */}
      {step === 'sanitize' && (
        <div style={panelStyle}>
          <h3 style={{ marginTop: 0 }}>🧹 Execute Sanitization</h3>
          <div style={{ display: 'grid', gap: 14, gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
            <label>Approval Code<input style={inputStyle} value={form.approval_code} onChange={e => handleField('approval_code', e.target.value)} /></label>
            <label>Target Confirmation<input style={inputStyle} value={form.target_confirmation} onChange={e => handleField('target_confirmation', e.target.value)} placeholder={`DEVICE-${form.device_id}`} /></label>
            <label>Execution Mode
              <select style={inputStyle} value={form.execution_mode} onChange={e => handleField('execution_mode', e.target.value)}>
                <option value="simulated">Simulated (Safe)</option><option value="dry_run">Dry Run</option>
                <option value="controlled_test_file">Controlled Test File</option>
              </select>
            </label>
          </div>
          {sanitizeResult ? <ResultCard title="Sanitization Result" data={sanitizeResult} /> : (
            <button style={{ ...btnStyle(loading), marginTop: 16 }} disabled={loading} onClick={handleSanitize}>
              {loading ? 'Executing...' : 'Execute Sanitization →'}
            </button>
          )}
          {sanitizeResult && <button style={{ ...btnStyle(false), marginTop: 12, background: '#34d399' }} onClick={() => setStep('verify')}>Proceed to Verification →</button>}
        </div>
      )}

      {/* Step 4: Verify */}
      {step === 'verify' && (
        <div style={panelStyle}>
          <h3 style={{ marginTop: 0 }}>✅ Verification</h3>
          {verifyResult ? <ResultCard title="Verification Result" data={verifyResult} /> : (
            <button style={btnStyle(loading)} disabled={loading} onClick={handleVerify}>
              {loading ? 'Verifying...' : 'Run Verification →'}
            </button>
          )}
          {verifyResult && <button style={{ ...btnStyle(false), marginTop: 12, background: '#34d399' }} onClick={() => setStep('forensics')}>Proceed to Forensics →</button>}
        </div>
      )}

      {/* Step 5: Forensics */}
      {step === 'forensics' && (
        <div style={panelStyle}>
          <h3 style={{ marginTop: 0 }}>🔬 Forensic Acquisition</h3>
          {forensicResult ? <ForensicDisplay data={forensicResult} /> : (
            <button style={btnStyle(loading)} disabled={loading} onClick={handleForensics}>
              {loading ? 'Acquiring...' : 'Start Forensic Acquisition →'}
            </button>
          )}
          {forensicResult && <button style={{ ...btnStyle(false), marginTop: 12, background: '#34d399' }} onClick={() => setStep('risk')}>Proceed to Risk Assessment →</button>}
        </div>
      )}

      {/* Step 6: Risk Assessment */}
      {step === 'risk' && (
        <div style={panelStyle}>
          <h3 style={{ marginTop: 0 }}>⚠️ EAFRA Risk Assessment</h3>
          {riskResult ? <RiskDisplay data={riskResult} /> : (
            <button style={btnStyle(loading)} disabled={loading} onClick={handleRisk}>
              {loading ? 'Assessing...' : 'Run Risk Assessment →'}
            </button>
          )}
          {riskResult && <button style={{ ...btnStyle(false), marginTop: 12, background: '#34d399' }} onClick={() => setStep('certificate')}>Proceed to Certificate →</button>}
        </div>
      )}

      {/* Step 7: Certificate */}
      {step === 'certificate' && (
        <div style={panelStyle}>
          <h3 style={{ marginTop: 0 }}>📜 Governance Certificate</h3>
          {certResult ? (
            <>
              <ResultCard title="Certificate Issued" data={certResult} />
              {auditEvents.length > 0 && <AuditTrail events={auditEvents} />}
            </>
          ) : (
            <button style={btnStyle(loading)} disabled={loading} onClick={handleCertificate}>
              {loading ? 'Issuing...' : 'Issue Certificate'}
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function PolicyDisplay({ data }) {
  const riskColor = { Clear: '#34d399', Purge: '#fbbf24', Destroy: '#f87171', 'Review Required': '#c084fc' };
  return (
    <div style={{ display: 'grid', gap: 12, gridTemplateColumns: '1fr 1fr', marginTop: 12 }}>
      <div style={{ padding: 16, borderRadius: 14, background: 'rgba(6, 95, 70, 0.3)', border: '1px solid #065f46' }}>
        <div style={{ color: '#94a3b8', fontSize: 11, textTransform: 'uppercase' }}>Device-Aware Recommendation</div>
        <div style={{ fontSize: '1.5rem', fontWeight: 700, color: riskColor[data.recommended_action] || '#38bdf8', marginTop: 4 }}>{data.recommended_action}</div>
        <div style={{ color: '#94a3b8', fontSize: 13, marginTop: 4 }}>Compatible: {data.capability_compatible ? '✅ Yes' : '❌ No'}</div>
      </div>
      <div style={{ padding: 16, borderRadius: 14, background: 'rgba(30, 41, 59, 0.6)', border: '1px solid #334155' }}>
        <div style={{ color: '#94a3b8', fontSize: 11, textTransform: 'uppercase' }}>Baseline (Device-Independent)</div>
        <div style={{ fontSize: '1.5rem', fontWeight: 700, color: '#94a3b8', marginTop: 4 }}>{data.baseline_action}</div>
        <div style={{ color: '#94a3b8', fontSize: 13, marginTop: 4 }}>Compatible: {data.baseline_compatible ? '✅ Yes' : '❌ No'}</div>
      </div>
      {data.rationale && <div style={{ gridColumn: '1/-1', color: '#cbd5e1', fontSize: 13, padding: '8px 12px', background: 'rgba(30,41,59,0.5)', borderRadius: 10 }}>💡 {data.rationale}</div>}
    </div>
  );
}

function ForensicDisplay({ data }) {
  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))' }}>
        <MiniStat label="Artifacts Found" value={data.recovered_artifact_count ?? data.artifacts_found ?? '—'} />
        <MiniStat label="Signature Hits" value={data.signature_hit_count ?? '—'} />
        <MiniStat label="Residual Ratio" value={data.residual_nonzero_ratio != null ? `${(data.residual_nonzero_ratio * 100).toFixed(1)}%` : '—'} />
        <MiniStat label="SHA-256 Hash" value={data.acquisition_hash ? data.acquisition_hash.substring(0, 16) + '...' : '—'} />
      </div>
    </div>
  );
}

function RiskDisplay({ data }) {
  const riskColors = { LOW: '#34d399', MEDIUM: '#fbbf24', HIGH: '#fb923c', CRITICAL: '#f87171', ABSTAINED: '#a78bfa' };
  const riskClass = data.risk_class || data.predicted_risk || 'UNKNOWN';
  const confidence = data.confidence || data.max_probability || 0;
  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ display: 'flex', gap: 16, alignItems: 'center', marginBottom: 12 }}>
        <div style={{ fontSize: '2rem', fontWeight: 800, color: riskColors[riskClass] || '#94a3b8' }}>{riskClass}</div>
        <div style={{ flex: 1 }}>
          <div style={{ color: '#94a3b8', fontSize: 12 }}>Confidence</div>
          <div style={{ background: '#1e293b', borderRadius: 999, height: 10, marginTop: 4 }}>
            <div style={{ background: riskColors[riskClass] || '#38bdf8', height: '100%', borderRadius: 999, width: `${confidence * 100}%`, transition: 'width 0.5s' }} />
          </div>
          <div style={{ color: '#cbd5e1', fontSize: 12, marginTop: 2 }}>{(confidence * 100).toFixed(1)}%</div>
        </div>
      </div>
      {data.decision_state && <div style={{ color: '#94a3b8', fontSize: 13 }}>Decision: <strong style={{ color: '#e2e8f0' }}>{data.decision_state}</strong></div>}
      {data.gate_state && <div style={{ color: '#94a3b8', fontSize: 13 }}>Evidence Gates: <strong style={{ color: data.gate_state === 'GATES_PASSED' ? '#34d399' : '#fbbf24' }}>{data.gate_state}</strong></div>}
      {data.shap_attributions && (
        <div style={{ marginTop: 12 }}>
          <div style={{ color: '#94a3b8', fontSize: 12, marginBottom: 6 }}>Top SHAP Feature Attributions:</div>
          {Object.entries(data.shap_attributions).slice(0, 6).map(([feat, val]) => (
            <div key={feat} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, padding: '2px 0' }}>
              <span style={{ color: '#cbd5e1' }}>{feat}</span>
              <span style={{ color: val > 0 ? '#f87171' : '#34d399', fontWeight: 600 }}>{val > 0 ? '+' : ''}{val.toFixed(4)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AuditTrail({ events }) {
  return (
    <div style={{ marginTop: 16 }}>
      <h4 style={{ marginBottom: 8 }}>🔗 Audit Trail</h4>
      <div style={{ maxHeight: 300, overflowY: 'auto', display: 'grid', gap: 6 }}>
        {events.map((e, i) => (
          <div key={i} style={{ padding: 10, borderRadius: 10, background: 'rgba(30,41,59,0.6)', fontSize: 13 }}>
            <span style={{ color: '#38bdf8', fontWeight: 600 }}>{e.event_type}</span>
            <span style={{ color: '#64748b', marginLeft: 8 }}>{e.timestamp || e.created_at}</span>
            {e.chain_hash && <span style={{ color: '#475569', marginLeft: 8, fontSize: 11 }}>#{e.chain_hash?.substring(0, 12)}</span>}
          </div>
        ))}
      </div>
    </div>
  );
}

function ResultCard({ title, data }) {
  return (
    <div style={{ marginTop: 12, padding: 14, borderRadius: 14, background: 'rgba(30,41,59,0.6)' }}>
      <div style={{ fontWeight: 700, marginBottom: 8 }}>{title}</div>
      <pre style={{ color: '#94a3b8', fontSize: 12, whiteSpace: 'pre-wrap', wordBreak: 'break-word', margin: 0, maxHeight: 200, overflowY: 'auto' }}>
        {JSON.stringify(data, null, 2)}
      </pre>
    </div>
  );
}

function MiniStat({ label, value }) {
  return (
    <div style={{ padding: 12, borderRadius: 12, background: 'rgba(30,41,59,0.7)' }}>
      <div style={{ color: '#94a3b8', fontSize: 11, textTransform: 'uppercase' }}>{label}</div>
      <div style={{ fontSize: '1.1rem', fontWeight: 600, marginTop: 4 }}>{value}</div>
    </div>
  );
}
