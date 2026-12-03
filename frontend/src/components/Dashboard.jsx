import React, { useEffect, useState } from 'react';
import api from '../api';

const RISK_LEVELS = [
  { riskClass: 'LOW', severity: 0 },
  { riskClass: 'MEDIUM', severity: 33.3 },
  { riskClass: 'HIGH', severity: 66.7 },
  { riskClass: 'CRITICAL', severity: 100 },
];
const RISK_CLASSES = RISK_LEVELS.map(({ riskClass }) => riskClass);
const RISK_SCALE_BANDS = [
  { band: 'low', start: 0, end: 16.65 },
  { band: 'medium', start: 16.65, end: 50 },
  { band: 'high', start: 50, end: 83.35 },
  { band: 'critical', start: 83.35, end: 100 },
];
const RISK_SCALE_RADIUS = 39;
const RISK_SCORE_RADIUS = 29;
const RISK_SCALE_CIRCUMFERENCE = 2 * Math.PI * RISK_SCALE_RADIUS;
const RISK_SCORE_CIRCUMFERENCE = 2 * Math.PI * RISK_SCORE_RADIUS;

function errorText(error, fallback) {
  const detail = error?.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
}

function normalizeRiskProbabilities(rawProbabilities) {
  const probabilities = rawProbabilities === null || rawProbabilities === undefined
    ? {}
    : typeof rawProbabilities === 'string'
      ? JSON.parse(rawProbabilities || '{}')
      : rawProbabilities;
  if (!probabilities || typeof probabilities !== 'object' || Array.isArray(probabilities)) {
    throw new Error('Invalid risk probability data.');
  }

  const values = RISK_CLASSES.map((riskClass) => {
    const rawValue = probabilities[riskClass];
    const value = rawValue === null || rawValue === undefined ? 0 : Number(rawValue);
    if (!Number.isFinite(value) || value < 0) {
      throw new Error('Invalid risk probability data.');
    }
    return { riskClass, value };
  });
  const total = values.reduce((sum, item) => sum + item.value, 0);
  return total > 0
    ? values.map(({ riskClass, value }) => ({ riskClass, probability: value / total }))
    : [];
}

function scoreBand(score) {
  if (score < 16.65) return 'low';
  if (score < 50) return 'medium';
  if (score < 83.35) return 'high';
  return 'critical';
}

export default function Dashboard({ onVerified }) {
  const [health, setHealth] = useState('checking');
  const [summary, setSummary] = useState(null);
  const [riskDistribution, setRiskDistribution] = useState([]);
  const [riskProfileError, setRiskProfileError] = useState('');
  const [cases, setCases] = useState([]);
  const [form, setForm] = useState({ case_name: '', target_path: '' });
  const [loading, setLoading] = useState(false);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState('');
  const [error, setError] = useState('');
  const riskScore = riskDistribution.reduce((total, item) => {
    const level = RISK_LEVELS.find(({ riskClass }) => riskClass === item.riskClass);
    return total + item.probability * (level?.severity || 0);
  }, 0);
  const hasRiskScore = riskDistribution.length > 0;
  const riskScoreBand = hasRiskScore ? scoreBand(riskScore) : 'low';

  useEffect(() => {
    let cancelled = false;

    async function loadDashboard() {
      const [healthResult, summaryResult, casesResult, riskCasesResult] = await Promise.allSettled([
        api.get('/health'),
        api.get('/dashboard/summary'),
        api.get('/verification/cases'),
        api.get('/cases'),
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

      if (riskCasesResult.status === 'fulfilled') {
        const riskCases = Array.isArray(riskCasesResult.value.data) ? riskCasesResult.value.data : [];
        const latestCase = riskCases[0];
        if (latestCase) {
          try {
            const bundleResponse = await api.get(`/cases/${latestCase.case_id}`);
            if (cancelled) return;
            setRiskDistribution(normalizeRiskProbabilities(
              bundleResponse.data?.risk_assessment?.class_probabilities_json
            ));
            setRiskProfileError('');
          } catch (riskError) {
            if (!cancelled) {
              setRiskDistribution([]);
              setRiskProfileError(errorText(riskError, 'Risk probabilities could not be loaded.'));
            }
          }
        } else {
          setRiskDistribution([]);
          setRiskProfileError('');
        }
      } else {
        setRiskDistribution([]);
        setRiskProfileError(errorText(riskCasesResult.reason, 'Risk probabilities could not be loaded.'));
      }

      if (cancelled) return;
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

  return (
    <div className="dashboard-layout">
      <div className="dashboard-top-row">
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
          </div>
        </section>

        <section className="dashboard-metric dashboard-risk-metric dashboard-risk-panel" aria-labelledby="risk-score-heading">
          <span id="risk-score-heading">Weighted Risk Score</span>
          <div className="dashboard-risk-distribution">
            <div className="dashboard-risk-donut">
              <svg
                className="dashboard-risk-gauge"
                viewBox="0 0 100 100"
                role="img"
                aria-label={
                  hasRiskScore
                    ? `Weighted severity score ${riskScore.toFixed(1)} out of 100`
                    : 'Weighted severity score unavailable'
                }
              >
                <circle className="dashboard-risk-gauge-track" cx="50" cy="50" r={RISK_SCALE_RADIUS} />
                {RISK_SCALE_BANDS.map(({ band, start, end }) => {
                  const segmentLength = ((end - start) / 100) * RISK_SCALE_CIRCUMFERENCE;
                  return (
                    <circle
                      key={band}
                      className={`dashboard-risk-gauge-scale dashboard-risk-scale-${band}`}
                      cx="50"
                      cy="50"
                      r={RISK_SCALE_RADIUS}
                      strokeDasharray={`${segmentLength} ${RISK_SCALE_CIRCUMFERENCE - segmentLength}`}
                      strokeDashoffset={-(start / 100) * RISK_SCALE_CIRCUMFERENCE}
                    />
                  );
                })}
                <circle className="dashboard-risk-score-track" cx="50" cy="50" r={RISK_SCORE_RADIUS} />
                <circle
                  className={`dashboard-risk-gauge-value dashboard-risk-score-${riskScoreBand}`}
                  cx="50"
                  cy="50"
                  r={RISK_SCORE_RADIUS}
                  strokeDasharray={RISK_SCORE_CIRCUMFERENCE}
                  strokeDashoffset={RISK_SCORE_CIRCUMFERENCE * (1 - riskScore / 100)}
                />
              </svg>
              <div className="dashboard-risk-gauge-label" aria-hidden="true">
                <strong>Severity</strong>
              </div>
            </div>
            {riskProfileError ? (
              <small className="dashboard-risk-empty">
                {riskProfileError}
              </small>
            ) : (
              <ul className="dashboard-risk-legend">
                {RISK_LEVELS.map(({ riskClass, severity }) => (
                  <li key={riskClass}>
                    <span>{riskClass}</span>
                    <div
                      className={`dashboard-probability-track dashboard-probability-${riskClass.toLowerCase()}`}
                      role="img"
                      aria-label={`${riskClass} severity: ${severity}`}
                    >
                      <span style={{ width: `${severity}%` }} />
                    </div>
                    <strong>{severity}</strong>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <small className="dashboard-risk-source">
            Probability-weighted severity
          </small>
        </section>
      </div>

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
