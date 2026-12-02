import React, { useState, useEffect } from 'react';
import workflowService from '../services/workflowService';

const panelStyle = {
  background: 'var(--asvrf-surface)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: 20,
  padding: 24,
  boxShadow: 'var(--asvrf-shadow)',
  backdropFilter: 'blur(12px)',
};

export default function ResearchBenchmarks() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activeTab, setActiveTab] = useState('adfi');

  useEffect(() => {
    workflowService.getResearchBenchmarks()
      .then((response) => setData(response?.data || response))
      .catch(e => setError(e?.response?.data?.detail || 'Failed to load benchmarks'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div style={panelStyle}>Loading research benchmarks...</div>;
  if (error) return <div style={{ ...panelStyle, color: 'var(--asvrf-muted)' }}>âš ï¸ {error}</div>;
  if (!data) return <div style={panelStyle}>No benchmark data available.</div>;

  const tabBtn = (key, label) => (
    <button key={key} onClick={() => setActiveTab(key)} style={{
      padding: '8px 16px', borderRadius: 999, border: 'none',
      background: activeTab === key ? 'var(--asvrf-ink)' : 'var(--asvrf-panel)',
      color: activeTab === key ? 'var(--asvrf-surface)' : 'var(--asvrf-muted)',
      fontWeight: 700, cursor: 'pointer', fontSize: '0.85rem',
    }}>{label}</button>
  );

  const adfiReport = data.adfi_report || data.adfi_evaluation;
  const eafraReport = data.eafra_report || data.eafra_evaluation;
  const policyReport = data.policy_report || data.policy_evaluation;
  const datasetProvenance = data.dataset_provenance || data.provenance_manifest;

  return (
    <section style={panelStyle}>
      <h2 style={{ marginTop: 0 }}>Research Benchmarks (M10)</h2>
      <div style={{ display: 'flex', gap: 8, marginBottom: 20, flexWrap: 'wrap' }}>
        {tabBtn('adfi', 'ADFI Model Comparison')}
        {tabBtn('eafra', 'EAFRA Ablation (B0-B6)')}
        {tabBtn('policy', 'D2 Policy Evaluation')}
        {tabBtn('provenance', 'Dataset Provenance')}
      </div>

      {activeTab === 'adfi' && adfiReport && <ADFITable report={adfiReport} />}
      {activeTab === 'eafra' && eafraReport && <EAFRATable report={eafraReport} />}
      {activeTab === 'policy' && policyReport && <PolicyTable report={policyReport} />}
      {activeTab === 'provenance' && datasetProvenance && <ProvenanceTable manifest={datasetProvenance} />}
      {(
        (activeTab === 'adfi' && !adfiReport) ||
        (activeTab === 'eafra' && !eafraReport) ||
        (activeTab === 'policy' && !policyReport) ||
        (activeTab === 'provenance' && !datasetProvenance)
      ) && <p className="empty-record">No data is available for this benchmark section.</p>}
    </section>
  );
}

function ADFITable({ report }) {
  const models = report.independent_test_comparison || {};
  return (
    <div>
      <h3>ADFI v2 â€” Independent Test Results (Sealed D5)</h3>
      <p style={{ color: 'var(--asvrf-muted)', fontSize: 13 }}>Partitioning: {report.partitioning_protocol}</p>
      <p style={{ color: 'var(--asvrf-muted)', fontSize: 13 }}>Selected Model: <strong style={{ color: 'var(--asvrf-ink)' }}>{report.selected_model}</strong></p>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ borderBottom: '1px solid var(--asvrf-line)' }}>
              <th style={thStyle}>Model</th><th style={thStyle}>Accuracy</th><th style={thStyle}>Macro-F1</th>
              <th style={thStyle}>ECE</th><th style={thStyle}>CI 95%</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(models).map(([name, m]) => (
              <tr key={name} style={{ borderBottom: '1px solid var(--asvrf-line)', background: name === report.selected_model ? 'var(--asvrf-input)' : 'transparent' }}>
                <td style={tdStyle}>{name === report.selected_model ? 'SELECTED - ' : ''}{name}</td>
                <td style={tdStyle}>{(m.accuracy * 100).toFixed(2)}%</td>
                <td style={tdStyle}>{m.macro_f1?.toFixed(4)}</td>
                <td style={tdStyle}>{m.calibration?.ece?.toFixed(4) || 'â€”'}</td>
                <td style={tdStyle}>{m.macro_f1_ci95 ? `[${m.macro_f1_ci95.ci_95_low?.toFixed(3)}, ${m.macro_f1_ci95.ci_95_high?.toFixed(3)}]` : 'â€”'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {report.feature_importance && (
        <div style={{ marginTop: 16 }}>
          <h4>Feature Importance</h4>
          {Object.entries(report.feature_importance).slice(0, 8).map(([feat, imp]) => (
            <div key={feat} style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
              <span style={{ color: 'var(--asvrf-muted)', fontSize: 12, width: 150 }}>{feat}</span>
              <div style={{ flex: 1, background: 'var(--asvrf-line)', borderRadius: 999, height: 8 }}>
                <div style={{ background: 'var(--asvrf-ink)', height: '100%', borderRadius: 999, width: `${imp * 100}%` }} />
              </div>
              <span style={{ color: 'var(--asvrf-ink)', fontSize: 12, width: 50, textAlign: 'right' }}>{(imp * 100).toFixed(1)}%</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function EAFRATable({ report }) {
  const ablation = report.ablation_suite || {};
  const rows = ['B0_RuleBaseline', 'B1_RF_OperationalOnly', 'B2_XGB_OperationalOnly', 'B3_ProbStackingOnly', 'B4_OperationalPlusForensic', 'B5_FullEAFRA_Ungated', 'B6_FullEAFRA_Gated'];
  return (
    <div>
      <h3>EAFRA Ablation Suite (B0-B6) - Independent Test</h3>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ borderBottom: '1px solid var(--asvrf-line)' }}>
              <th style={thStyle}>Ablation</th><th style={thStyle}>Accuracy</th><th style={thStyle}>Macro-F1</th>
              <th style={thStyle}>Unsup. LOW Rate</th><th style={thStyle}>Coverage</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(name => {
              const b = ablation[name];
              if (!b) return null;
              const it = b.independent_test || {};
              const sel = it.selective_classification || {};
              const safety = it.safety || {};
              const acc = sel.accuracy != null ? sel.accuracy : it.accuracy;
              return (
                <tr key={name} style={{ borderBottom: '1px solid var(--asvrf-line)', background: name.includes('B5') || name.includes('B6') ? 'var(--asvrf-input)' : 'transparent' }}>
                  <td style={tdStyle}>{name}</td>
                  <td style={tdStyle}>{acc != null ? `${(acc * 100).toFixed(2)}%` : 'â€”'}</td>
                  <td style={tdStyle}>{(sel.macro_f1 || it.macro_f1)?.toFixed(4) || 'â€”'}</td>
                  <td style={tdStyle}>{safety.unsupported_low_risk_rate != null ? safety.unsupported_low_risk_rate.toFixed(4) : 'â€”'}</td>
                  <td style={tdStyle}>{safety.coverage != null ? `${(safety.coverage * 100).toFixed(1)}%` : '100%'}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {report.hypotheses_summary && (
        <div style={{ marginTop: 16, display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))' }}>
          <HypothesisCard title="H2: Evidence Fusion" data={report.hypotheses_summary.H2_evidence_fusion} />
          <HypothesisCard title="H3: Evidence Gates" data={report.hypotheses_summary.H3_evidence_gates} />
          <HypothesisCard title="H4: Calibration" data={report.hypotheses_summary.H4_calibration} />
        </div>
      )}
    </div>
  );
}

function HypothesisCard({ title, data }) {
  if (!data) return null;
  return (
    <div style={{ padding: 14, borderRadius: 14, background: 'var(--asvrf-panel)' }}>
      <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 8 }}>{title}</div>
      {Object.entries(data).map(([k, v]) => (
        <div key={k} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '2px 0' }}>
          <span style={{ color: 'var(--asvrf-muted)' }}>{k.replace(/_/g, ' ')}</span>
          <span style={{ color: 'var(--asvrf-ink)', fontWeight: 600 }}>{typeof v === 'number' ? v.toFixed(4) : String(v)}</span>
        </div>
      ))}
    </div>
  );
}

function PolicyTable({ report }) {
  return (
    <div>
      <h3>D2 Policy Evaluation - NIST SP 800-88 Rev. 2</h3>
      <div style={{ display: 'grid', gap: 16, gridTemplateColumns: '1fr 1fr', marginTop: 12 }}>
        <div style={{ padding: 16, borderRadius: 14, background: 'var(--asvrf-panel)', border: '1px solid var(--asvrf-line)' }}>
          <div style={{ color: 'var(--asvrf-ink)', fontWeight: 700, marginBottom: 8 }}>Device-Aware Planner</div>
          <MetricRow label="Agreement Rate" value={`${((report.device_aware_planner?.policy_agreement_rate || 0) * 100).toFixed(1)}%`} />
          <MetricRow label="Capability Agreement" value={`${((report.device_aware_planner?.capability_compatibility_agreement || 0) * 100).toFixed(1)}%`} />
          <MetricRow label="Unsafe Rate" value={`${((report.device_aware_planner?.unsafe_recommendation_rate || 0) * 100).toFixed(1)}%`} good={report.device_aware_planner?.unsafe_recommendation_rate === 0} />
        </div>
        <div style={{ padding: 16, borderRadius: 14, background: 'var(--asvrf-panel)', border: '1px solid var(--asvrf-line)' }}>
          <div style={{ color: 'var(--asvrf-muted)', fontWeight: 700, marginBottom: 8 }}>Device-Independent Baseline</div>
          <MetricRow label="Agreement Rate" value={`${((report.device_independent_baseline?.policy_agreement_rate || 0) * 100).toFixed(1)}%`} />
          <MetricRow label="Capability Agreement" value={`${((report.device_independent_baseline?.capability_compatibility_agreement || 0) * 100).toFixed(1)}%`} />
          <MetricRow label="Unsafe Rate" value={`${((report.device_independent_baseline?.unsafe_recommendation_rate || 0) * 100).toFixed(1)}%`} />
        </div>
      </div>
    </div>
  );
}

function MetricRow({ label, value, good }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, padding: '3px 0' }}>
      <span style={{ color: 'var(--asvrf-muted)' }}>{label}</span>
      <span style={{ color: good ? 'var(--asvrf-ink)' : 'var(--asvrf-ink)', fontWeight: 600 }}>{value}</span>
    </div>
  );
}

function ProvenanceTable({ manifest }) {
  const datasets = manifest.datasets || {};
  return (
    <div>
      <h3>Dataset Provenance Manifest</h3>
      <p style={{ color: 'var(--asvrf-muted)', fontSize: 13 }}>Schema: {manifest.schema_version} | Seed: {manifest.generator_seed}</p>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ borderBottom: '1px solid var(--asvrf-line)' }}>
              <th style={thStyle}>Dataset</th><th style={thStyle}>Rows</th><th style={thStyle}>SHA-256 (prefix)</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(datasets).map(([name, meta]) => (
              <tr key={name} style={{ borderBottom: '1px solid var(--asvrf-line)' }}>
                <td style={tdStyle}>{name}</td>
                <td style={tdStyle}>{meta.rows}</td>
                <td style={{ ...tdStyle, fontFamily: 'monospace', fontSize: 11 }}>{meta.sha256?.substring(0, 24)}...</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const thStyle = { textAlign: 'left', padding: '8px 12px', color: 'var(--asvrf-muted)', fontWeight: 600 };
const tdStyle = { padding: '8px 12px', color: 'var(--asvrf-ink)' };





