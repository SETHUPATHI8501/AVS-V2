import React from 'react';

const cardStyle = {
  background: 'var(--asvrf-surface)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: 'var(--asvrf-radius)',
  padding: '24px',
  boxShadow: 'var(--asvrf-shadow)',
  color: 'var(--asvrf-ink)',
};

const categoryBadgeStyle = (category) => {
  let bg = 'var(--asvrf-panel)';
  let color = 'var(--asvrf-muted)';
  let border = 'var(--asvrf-line)';

  if (category?.includes('NVMe')) {
    bg = 'rgba(56, 189, 248, 0.2)';
    color = '#38bdf8';
  } else if (category?.includes('SATA')) {
    bg = 'rgba(168, 85, 247, 0.2)';
    color = '#c084fc';
  } else if (category?.includes('Hard Disk')) {
    bg = 'rgba(251, 146, 60, 0.2)';
    color = '#fb923c';
  } else if (category?.includes('USB')) {
    bg = 'rgba(52, 211, 153, 0.2)';
    color = '#34d399';
  } else if (category?.includes('Legacy') || category?.includes('Unknown')) {
    bg = 'rgba(244, 63, 94, 0.2)';
    color = '#f43f5e';
  }

  return {
    display: 'inline-block',
    padding: '6px 16px',
    borderRadius: '9999px',
    fontSize: '0.9rem',
    fontWeight: 700,
    background: bg,
    color: color,
    border: `1px solid ${border}`,
  };
};

export default function FingerprintResult({ result }) {
  if (!result) return null;

  const confidencePct = Math.round((result.confidence || 0) * 100);

  let confidenceColor = '#34d399'; // Green
  if (confidencePct < 65) {
    confidenceColor = '#fca5a5'; // Red
  } else if (confidencePct < 85) {
    confidenceColor = '#fbbf24'; // Yellow
  }

  let parsedAttributes = {};
  if (result.input_attributes) {
    try {
      parsedAttributes = typeof result.input_attributes === 'string' ? JSON.parse(result.input_attributes) : result.input_attributes;
    } catch (e) {
      parsedAttributes = {};
    }
  }

  return (
    <div style={cardStyle}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 12, marginBottom: 20 }}>
        <div>
          <div style={{ fontSize: '0.75rem', color: '#38bdf8', textTransform: 'uppercase', letterSpacing: '0.15em', fontWeight: 700 }}>
            AI Device Fingerprint Classification
          </div>
          <h3 style={{ fontSize: '1.6rem', margin: '6px 0 8px 0', color: 'var(--asvrf-ink)' }}>
            {result.device_name}
          </h3>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <strong style={{ color: '#ef4444', fontSize: '0.75rem', letterSpacing: '0.06em' }}>WARNING</strong>
            <strong style={{ color: '#ef4444', fontSize: '0.75rem', letterSpacing: '0.06em' }}>WARNING</strong>
          </div>
        </div>

        <div style={{ textAlign: 'right' }}>
          <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase', letterSpacing: '0.12em' }}>Model Version</div>
          <div style={{ fontSize: '0.9rem', fontWeight: 700, color: '#38bdf8', marginTop: 2 }}>{result.model_version}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)', marginTop: 2 }}>
            Dataset: <span style={{ color: '#fbbf24' }}>Simulated Baseline</span>
          </div>
        </div>
      </div>

      {/* Uncertainty Warning Banner */}
      {result.uncertainty_warning && (
        <div
          style={{
            background: 'rgba(239, 68, 68, 0.12)',
            border: '1px solid rgba(239, 68, 68, 0.35)',
            borderRadius: '12px',
            padding: '12px 16px',
            marginBottom: '20px',
            display: 'flex',
            alignItems: 'center',
            gap: '12px',
          }}
        >
          <strong style={{ color: '#ef4444', fontSize: '0.75rem', letterSpacing: '0.06em' }}>WARNING</strong>
          <div style={{ fontSize: '0.85rem', color: '#fca5a5' }}>
            <strong>Uncertainty Alert:</strong> {result.uncertainty_warning}
          </div>
        </div>
      )}

      {/* Confidence Score Bar */}
      <div style={{ background: 'var(--asvrf-panel)', padding: '16px', borderRadius: '14px', marginBottom: '20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <span style={{ fontSize: '0.8rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase', letterSpacing: '0.12em' }}>
            Classification Confidence Estimate
          </span>
          <span style={{ fontSize: '1.2rem', fontWeight: 800, color: confidenceColor }}>
            {confidencePct}%
          </span>
        </div>
        <div style={{ width: '100%', height: '10px', background: 'var(--asvrf-input)', borderRadius: '9999px', overflow: 'hidden' }}>
          <div
            style={{
              width: `${confidencePct}%`,
              height: '100%',
              background: confidenceColor,
              borderRadius: '9999px',
              transition: 'width 0.5s ease',
            }}
          />
        </div>
      </div>

      {/* Input Attributes Grid */}
      <div>
        <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase', letterSpacing: '0.12em', marginBottom: '10px' }}>
          Extracted Feature Inputs
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12 }}>
          <AttrTile label="Capacity" value={`${parsedAttributes.capacity_gb ?? 'Unknown'} GB`} />
          <AttrTile label="Interface" value={parsedAttributes.interface || 'Unknown'} />
          <AttrTile label="Device Type" value={parsedAttributes.device_type || 'Unknown'} />
          <AttrTile label="Filesystem" value={parsedAttributes.filesystem || 'Unknown'} />
          <AttrTile label="Manufacturer/Vendor" value={parsedAttributes.manufacturer_vendor || 'Unknown'} />
          <AttrTile label="Read-Only Status" value={parsedAttributes.read_only ? 'Read-Only' : 'Read-Write'} />
        </div>
      </div>

      <div style={{ marginTop: '16px', fontSize: '0.75rem', color: 'var(--asvrf-muted)', textAlign: 'right' }}>
        Prediction Generated: {result.created_at ? new Date(result.created_at).toLocaleString() : 'Just now'}
      </div>
    </div>
  );
}

function AttrTile({ label, value }) {
  return (
    <div style={{ background: 'var(--asvrf-panel)', padding: '10px 12px', borderRadius: '10px', border: '1px solid var(--asvrf-line)' }}>
      <div style={{ fontSize: '0.7rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase' }}>{label}</div>
      <div style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--asvrf-ink)', marginTop: 2 }}>{value}</div>
    </div>
  );
}

