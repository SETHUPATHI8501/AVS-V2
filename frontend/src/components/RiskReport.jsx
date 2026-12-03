import React from 'react';

export default function RiskReport({ result }) {
  const assessment = result?.risk_assessment;
  const isCaseAssessment = typeof assessment?.decision_state === 'string';
  const score = assessment?.risk_score;
  const explanation = assessment?.explanation;
  const hasScore = typeof score === 'number' && Number.isFinite(score);
  const scorePercent = hasScore
    ? Math.max(0, Math.min(100, Math.round(score * 100)))
    : null;

  return (
    <section
      style={{
        background: 'var(--asvrf-surface)',
        border: '1px solid var(--asvrf-line)',
        borderTop: '3px solid var(--asvrf-cyan)',
        borderRadius: 20,
        padding: 24,
        boxShadow: 'var(--asvrf-shadow)',
      }}
    >
      <h2 style={{ marginTop: 0 }}>{isCaseAssessment ? 'Case Risk Assessment' : 'Risk Report'}</h2>
      {result ? (
        isCaseAssessment ? (
          <div style={{ display: 'grid', gap: 14 }}>
            <div style={{ color: 'var(--asvrf-muted)', fontSize: 14 }}>
              Case: {result.case?.title || result.case?.case_id || 'N/A'} · {result.case?.case_id || 'ID unavailable'}
            </div>
            <div style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))' }}>
              <Metric label="Decision state" value={assessment.decision_state} />
              <Metric label="Risk class" value={assessment.predicted_risk_class || 'Not assigned'} />
              <Metric label="Model confidence" value={`${(Number(assessment.confidence || 0) * 100).toFixed(2)}%`} />
              <Metric label="Evidence gate" value={result.evidence_quality?.hard_gate_status || 'Not available'} />
              <Metric label="Model version" value={assessment.model_version || 'Not available'} />
              <Metric label="Policy version" value={assessment.policy_version || 'Not available'} />
            </div>
            {assessment.abstained && (
              <div className="module-error" role="status">
                The model abstained; no risk class is being presented as a validated conclusion.
                {assessment.abstention_reason ? ` ${assessment.abstention_reason}` : ''}
              </div>
            )}
            {assessment.recommended_next_action && (
              <p style={{ color: 'var(--asvrf-ink)', margin: 0 }}>
                Recommended next action: {assessment.recommended_next_action}
              </p>
            )}
            <details className="json-record">
              <summary>Assessment details</summary>
              <pre>{JSON.stringify(assessment, null, 2)}</pre>
            </details>
          </div>
        ) : (
        <div style={{ display: 'grid', gap: 14 }}>
          <div
            style={{
              padding: 18,
              borderRadius: 14,
              background: 'var(--asvrf-panel)',
              border: '1px solid var(--asvrf-line)',
            }}
          >
            <div style={{ color: 'var(--asvrf-muted)', fontSize: 12, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase' }}>
              Risk Score
            </div>
            <div style={{ color: 'var(--asvrf-cyan)', fontSize: '2.2rem', fontWeight: 800, lineHeight: 1.3 }}>
              {hasScore ? `${Math.round(score * 100)}%` : 'N/A'}
            </div>
            <div
              role="progressbar"
              aria-label="Risk score"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={scorePercent ?? 0}
              style={{
                height: 8,
                marginTop: 12,
                borderRadius: 999,
                overflow: 'hidden',
                background: 'var(--asvrf-line)',
              }}
            >
              <div
                style={{
                  width: `${scorePercent ?? 0}%`,
                  height: '100%',
                  borderRadius: 999,
                  background: 'var(--asvrf-cyan)',
                  transition: 'width 250ms ease',
                }}
              />
            </div>
          </div>
          <p style={{ color: 'var(--asvrf-ink)', margin: 0 }}>{explanation}</p>
          <div style={{ color: 'var(--asvrf-muted)', fontSize: 14 }}>
            Case: {result.case?.case_name || 'N/A'}
          </div>
          <div style={{ color: 'var(--asvrf-muted)', fontSize: 14, overflowWrap: 'anywhere' }}>
            Fingerprint: {result.fingerprints?.[0]?.hash_value || 'N/A'}
          </div>
        </div>
        )
      ) : (
        <p style={{ color: 'var(--asvrf-ink)', marginBottom: 0 }}>
          Verification results will appear here once the backend records a completed case and risk assessment.
        </p>
      )}
    </section>
  );
}

function Metric({ label, value }) {
  return (
    <div style={{ padding: 14, borderRadius: 12, background: 'var(--asvrf-panel)', border: '1px solid var(--asvrf-line)' }}>
      <div style={{ color: 'var(--asvrf-muted)', fontSize: 11, fontWeight: 700, textTransform: 'uppercase' }}>
        {label}
      </div>
      <strong style={{ color: 'var(--asvrf-ink)', display: 'block', marginTop: 6, overflowWrap: 'anywhere' }}>
        {value}
      </strong>
    </div>
  );
}
