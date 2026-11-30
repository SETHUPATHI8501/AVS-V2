import React, { useEffect, useState } from 'react';
import api from '../api';

function errorText(error, fallback) {
  const detail = error?.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
}

export default function Dashboard({ onVerified }) {
  const [health, setHealth] = useState('checking');
  const [summary, setSummary] = useState(null);
  const [cases, setCases] = useState([]);
  const [form, setForm] = useState({ case_name: '', target_path: '' });
  const [loading, setLoading] = useState(false);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;

    async function loadDashboard() {
      const [healthResult, summaryResult, casesResult] = await Promise.allSettled([
        api.get('/health'),
        api.get('/dashboard/summary'),
        api.get('/verification/cases'),
      ]);
      if (cancelled) return;

      setHealth(
        healthResult.status === 'fulfilled'
          ? healthResult.value.data.status || 'ok'
          : 'offline'
      );
      if (summaryResult.status === 'fulfilled') {
        setSummary(summaryResult.value.data);
      } else {
        setSummaryError(errorText(summaryResult.reason, 'Dashboard metrics could not be loaded.'));
      }
      if (casesResult.status === 'fulfilled') {
        setCases(Array.isArray(casesResult.value.data) ? casesResult.value.data : []);
      }
      setSummaryLoading(false);
    }

    loadDashboard();
    return () => { cancelled = true; };
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    setLoading(true);
    setError('');

    try {
      const response = await api.post('/verification/run', form);
      onVerified(response.data);
      setCases((currentCases) => [response.data.case, ...currentCases]);
      setForm({ case_name: '', target_path: '' });
    } catch (submitError) {
      setError(errorText(submitError, 'Verification request failed.'));
    } finally {
      setLoading(false);
    }
  }

  const averageRisk = summary?.average_recovery_risk;

  return (
    <div className="dashboard-layout">
      <section className="dashboard-overview">
        <div className="dashboard-heading">
          <div>
            <h2>Dashboard</h2>
            <p className="muted-text">Live inventory and case workflow activity.</p>
          </div>
          <span className={`status-pill${health === 'offline' ? ' status-pill-offline' : ''}`}>
            API {health}
          </span>
        </div>

        {summaryError && <div className="module-error" role="alert">{summaryError}</div>}

        <div className="dashboard-metrics">
          <Metric
            label="Registered Devices"
            value={summaryLoading ? '…' : summary?.registered_devices ?? 0}
            detail="Storage media in inventory"
          />
          <Metric
            label="Sanitization Runs"
            value={summaryLoading ? '…' : summary?.sanitization_runs ?? 0}
            detail="Recorded execution attempts"
          />
          <Metric
            label="Total Trust Certificates"
            value={summaryLoading ? '…' : summary?.trust_certificates ?? 0}
            detail="Issued case certificates"
          />
          <Metric
            label="Average Recovery Risk"
            value={
              summaryLoading
                ? '…'
                : averageRisk === null || averageRisk === undefined
                  ? 'N/A'
                  : `${averageRisk.toFixed(1)}%`
            }
            detail={
              summary?.risk_assessments_in_average
                ? `${summary.risk_assessments_in_average} non-abstained assessment(s)`
                : 'No eligible risk assessments'
            }
          />
        </div>
        <p className="dashboard-risk-note">
          Risk is the mean expected severity index from model probabilities
          (LOW 0, MEDIUM 33, HIGH 67, CRITICAL 100). Abstained assessments are excluded.
        </p>
      </section>

      <section className="workspace-panel">
        <div className="panel-heading">
          <div>
            <h3>Workflow flowchart</h3>
            <p className="muted-text">Recorded progress across the media verification lifecycle.</p>
          </div>
        </div>
        {summary?.flowchart?.length ? (
          <div className="dashboard-flowchart" aria-label="Media verification workflow">
            {summary.flowchart.map((stage, index) => (
              <React.Fragment key={stage.key}>
                <div className="dashboard-flow-stage">
                  <span>{stage.label}</span>
                  <strong>{stage.count}</strong>
                </div>
                {index < summary.flowchart.length - 1 && (
                  <span className="dashboard-flow-arrow" aria-hidden="true">→</span>
                )}
              </React.Fragment>
            ))}
          </div>
        ) : (
          <div className="empty-record">
            {summaryLoading ? 'Loading workflow counts...' : 'No workflow summary is available.'}
          </div>
        )}
      </section>

      <section className="workspace-panel">
        <div className="panel-heading">
          <div>
            <h3>Media matrix</h3>
            <p className="muted-text">Devices, cases, sanitization attempts, and certificates by media type.</p>
          </div>
        </div>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Media type</th>
                <th scope="col">Devices</th>
                <th scope="col">Cases</th>
                <th scope="col">Runs</th>
                <th scope="col">Certificates</th>
              </tr>
            </thead>
            <tbody>
              {summary?.media_matrix?.length ? summary.media_matrix.map((row) => (
                <tr key={row.media_type}>
                  <td>{row.media_type}</td>
                  <td>{row.registered_devices}</td>
                  <td>{row.cases}</td>
                  <td>{row.sanitization_runs}</td>
                  <td>{row.trust_certificates}</td>
                </tr>
              )) : (
                <tr>
                  <td colSpan="5">
                    {summaryLoading ? 'Loading media records...' : 'No registered media to display.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="workspace-panel">
        <div className="panel-heading">
          <div>
            <h3>Quick verification</h3>
            <p className="muted-text">Run the file-based verification workflow.</p>
          </div>
        </div>
        <form onSubmit={handleSubmit} className="dashboard-verification-form">
          <Field
            label="Case name"
            value={form.case_name}
            onChange={(value) => setForm((current) => ({ ...current, case_name: value }))}
            placeholder="Disk image review"
          />
          <Field
            label="Target path"
            value={form.target_path}
            onChange={(value) => setForm((current) => ({ ...current, target_path: value }))}
            placeholder="C:/evidence/sample.img"
          />
          {error && <div className="module-error" role="alert">{error}</div>}
          <button
            className="button button-primary"
            type="submit"
            disabled={loading || !form.case_name || !form.target_path}
          >
            {loading ? 'Running verification...' : 'Run verification'}
          </button>
        </form>
      </section>

      <section className="workspace-panel">
        <div className="panel-heading">
          <div>
            <h3>Recent verification cases</h3>
            <p className="muted-text">Latest file-based verification records.</p>
          </div>
        </div>
        <div className="dashboard-recent-cases">
          {cases.length ? cases.map((verificationCase) => (
            <CaseRow key={verificationCase.id} item={verificationCase} />
          )) : (
            <div className="empty-record">No verification cases have been run yet.</div>
          )}
        </div>
      </section>
    </div>
  );
}

function Metric({ label, value, detail }) {
  return (
    <article className="dashboard-metric">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </article>
  );
}

function Field({ label, value, onChange, placeholder }) {
  return (
    <label className="workflow-field">
      <span>{label}</span>
      <input
        className="form-control"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        required
      />
    </label>
  );
}

function CaseRow({ item }) {
  return (
    <article className="dashboard-case-row">
      <strong>{item.case_name}</strong>
      <span>{item.target_path}</span>
      <small>{item.status}</small>
    </article>
  );
}
