import React, { useEffect, useState } from 'react';
import api from '../api';

const panelStyle = {
  background: 'var(--asvrf-surface)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: 20,
  padding: 24,
  boxShadow: 'var(--asvrf-shadow)',
  backdropFilter: 'blur(12px)',
};

export default function Dashboard({ onVerified }) {
  const [health, setHealth] = useState('checking...');
  const [cases, setCases] = useState([]);
  const [form, setForm] = useState({ case_name: '', target_path: '' });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([api.get('/health'), api.get('/verification/cases')])
      .then(([healthResponse, casesResponse]) => {
        setHealth(healthResponse.data.status || 'ok');
        setCases(Array.isArray(casesResponse.data) ? casesResponse.data : []);
      })
      .catch(() => setHealth('offline'));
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
      setError(submitError?.response?.data?.detail || 'Verification request failed.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <section style={{ ...panelStyle, display: 'grid', gap: 24 }}>
      <div>
        <h2 style={{ marginTop: 0 }}>Dashboard</h2>
        <div style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
          <Metric label="API" value={health === "offline" ? "Offline" : health} />
          <Metric label="Case Pipeline" value="Ready" />
          <Metric label="Risk Engine" value="Heuristic" />
        </div>
      </div>

      <form onSubmit={handleSubmit} style={{ display: 'grid', gap: 16 }}>
        <div style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
          <Field
            label="Case Name"
            value={form.case_name}
            onChange={(value) => setForm((current) => ({ ...current, case_name: value }))}
            placeholder="Disk image review"
          />
          <Field
            label="Target Path"
            value={form.target_path}
            onChange={(value) => setForm((current) => ({ ...current, target_path: value }))}
            placeholder="C:/evidence/sample.img"
          />
        </div>
        {error ? <div style={{ color: 'var(--asvrf-danger)' }}>{error}</div> : null}
        <button
          type="submit"
          disabled={loading || !form.case_name || !form.target_path}
          style={{
            justifySelf: 'start',
            border: 'none',
            borderRadius: 999,
            padding: '12px 20px',
            background: loading ? '#334155' : '#38bdf8',
            color: '#020617',
            fontWeight: 700,
            cursor: loading ? 'wait' : 'pointer',
          }}
        >
          {loading ? 'Running verification...' : 'Run verification'}
        </button>
      </form>

      <div>
        <h3 style={{ marginTop: 0 }}>Recent cases</h3>
        <div style={{ display: 'grid', gap: 10 }}>
          {cases.length > 0 ? cases.map((verificationCase) => <CaseRow key={verificationCase.id} item={verificationCase} />) : <EmptyState />}
        </div>
      </div>
    </section>
  );
}

function Metric({ label, value }) {
  return (
    <div style={{ padding: 16, borderRadius: 16, background: 'var(--asvrf-panel)' }}>
      <div style={{ color: 'var(--asvrf-muted)', fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.16em' }}>{label}</div>
      <div style={{ fontSize: '1.5rem', marginTop: 8 }}>{value}</div>
    </div>
  );
}

function Field({ label, value, onChange, placeholder }) {
  return (
    <label style={{ display: 'grid', gap: 8 }}>
      <span style={{ color: 'var(--asvrf-muted)', fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.16em' }}>{label}</span>
      <input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        style={{
          borderRadius: 12,
          border: '1px solid var(--asvrf-line)',
          background: 'var(--asvrf-input)',
          color: 'var(--asvrf-ink)',
          padding: '12px 14px',
        }}
      />
    </label>
  );
}

function CaseRow({ item }) {
  return (
    <div style={{ padding: 14, borderRadius: 14, background: 'var(--asvrf-panel)' }}>
      <div style={{ fontWeight: 700 }}>{item.case_name}</div>
      <div style={{ color: 'var(--asvrf-muted)', fontSize: 14 }}>{item.target_path}</div>
      <div style={{ color: '#38bdf8', fontSize: 12, marginTop: 6, textTransform: 'uppercase', letterSpacing: '0.12em' }}>{item.status}</div>
    </div>
  );
}

function EmptyState() {
  return <div style={{ color: 'var(--asvrf-muted)' }}>No cases have been run yet.</div>;
}


