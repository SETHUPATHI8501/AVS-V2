import React, { useState } from 'react';

const tableHeaderStyle = {
  padding: '12px 16px',
  textAlign: 'left',
  fontSize: '0.75rem',
  fontWeight: 700,
  textTransform: 'uppercase',
  letterSpacing: '0.1em',
  color: 'var(--asvrf-muted)',
  borderBottom: '1px solid var(--asvrf-line)',
};

const tableCellStyle = {
  padding: '14px 16px',
  fontSize: '0.85rem',
  color: 'var(--asvrf-ink)',
  borderBottom: '1px solid var(--asvrf-line)',
};

export default function FingerprintHistory({ history = [] }) {
  const [search, setSearch] = useState('');

  const filteredHistory = history.filter((item) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      item.device_id?.toLowerCase().includes(q) ||
      item.device_name?.toLowerCase().includes(q) ||
      item.predicted_category?.toLowerCase().includes(q) ||
      item.model_version?.toLowerCase().includes(q)
    );
  });

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <h3 style={{ margin: 0, fontSize: '1.2rem', color: 'var(--asvrf-ink)' }}>
          Prediction History ({history.length})
        </h3>
        <input
          type="text"
          placeholder="Filter history by device, category, model..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{
            padding: '8px 14px',
            borderRadius: '10px',
            border: '1px solid var(--asvrf-line)',
            background: 'var(--asvrf-input)',
            color: 'var(--asvrf-ink)',
            fontSize: '0.85rem',
            outline: 'none',
            minWidth: '240px',
          }}
        />
      </div>

      <div style={{ overflowX: 'auto', borderRadius: '16px', border: '1px solid var(--asvrf-line)', background: 'var(--asvrf-surface)' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', textWidth: 'left' }}>
          <thead>
            <tr>
              <th style={tableHeaderStyle}>Device ID</th>
              <th style={tableHeaderStyle}>Device Name</th>
              <th style={tableHeaderStyle}>Predicted Category</th>
              <th style={tableHeaderStyle}>Confidence</th>
              <th style={tableHeaderStyle}>Model Version</th>
              <th style={tableHeaderStyle}>Alert / Status</th>
              <th style={tableHeaderStyle}>Timestamp</th>
            </tr>
          </thead>
          <tbody>
            {filteredHistory.length > 0 ? (
              filteredHistory.map((item) => {
                const confPct = Math.round((item.confidence || 0) * 100);
                let confColor = '#34d399';
                if (confPct < 65) confColor = '#fca5a5';
                else if (confPct < 85) confColor = '#fbbf24';

                return (
                  <tr key={item.id}>
                    <td style={{ ...tableCellStyle, fontFamily: 'monospace', color: '#38bdf8' }}>{item.device_id}</td>
                    <td style={{ ...tableCellStyle, fontWeight: 600 }}>{item.device_name}</td>
                    <td style={tableCellStyle}>
                      <span style={{ fontWeight: 600, color: 'var(--asvrf-ink)' }}>{item.predicted_category}</span>
                    </td>
                    <td style={{ ...tableCellStyle, fontWeight: 700, color: confColor }}>{confPct}%</td>
                    <td style={{ ...tableCellStyle, color: '#94a3b8', fontSize: '0.8rem' }}>{item.model_version}</td>
                    <td style={tableCellStyle}>
                      {item.uncertainty_warning ? (
                        <span style={{ color: '#fca5a5', fontSize: '0.75rem' }}>Warning</span>
                      ) : (
                        <span style={{ color: '#34d399', fontSize: '0.75rem' }}>High Confidence</span>
                      )}
                    </td>
                    <td style={{ ...tableCellStyle, color: '#94a3b8', fontSize: '0.8rem' }}>
                      {item.created_at ? new Date(item.created_at).toLocaleString() : 'N/A'}
                    </td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan={7} style={{ ...tableCellStyle, textAlign: 'center', padding: '30px', color: '#94a3b8' }}>
                  {history.length === 0
                    ? 'No fingerprint predictions recorded yet. Select a device above and click "Run AI Fingerprint".'
                    : 'No historical records match your search filter.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

