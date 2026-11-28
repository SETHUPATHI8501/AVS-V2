import React from 'react';

export default function RiskReport({ result }) {
  const score = result?.risk_assessment?.risk_score;
  const explanation = result?.risk_assessment?.explanation;

  return (
    <section
      style={{
        background: 'linear-gradient(135deg, rgba(14, 165, 233, 0.14), rgba(15, 23, 42, 0.7))',
        border: '1px solid rgba(56, 189, 248, 0.2)',
        borderRadius: 20,
        padding: 24,
      }}
    >
      <h2 style={{ marginTop: 0 }}>Risk Report</h2>
      {result ? (
        <div style={{ display: 'grid', gap: 10 }}>
          <div style={{ fontSize: '2rem', fontWeight: 800 }}>{typeof score === 'number' ? `${Math.round(score * 100)}%` : 'N/A'}</div>
          <p style={{ color: '#cbd5e1', margin: 0 }}>{explanation}</p>
          <div style={{ color: '#94a3b8', fontSize: 14 }}>Case: {result.case.case_name}</div>
          <div style={{ color: '#94a3b8', fontSize: 14 }}>Fingerprint: {result.fingerprints?.[0]?.hash_value}</div>
        </div>
      ) : (
        <p style={{ color: '#cbd5e1', marginBottom: 0 }}>
          Verification results will appear here once the backend records a completed case and risk assessment.
        </p>
      )}
    </section>
  );
}
