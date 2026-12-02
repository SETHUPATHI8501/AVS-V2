import React from 'react';

const modalOverlayStyle = {
  position: 'fixed',
  top: 0,
  left: 0,
  right: 0,
  bottom: 0,
  backgroundColor: 'var(--asvrf-overlay)',
  backdropFilter: 'blur(8px)',
  display: 'flex',
  justifyContent: 'center',
  alignItems: 'center',
  zIndex: 1000,
  padding: '20px',
};

const modalContentStyle = {
  background: 'var(--asvrf-surface)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: '24px',
  width: '100%',
  maxWidth: '720px',
  maxHeight: '90vh',
  overflowY: 'auto',
  boxShadow: 'var(--asvrf-shadow)',
  padding: '32px',
  color: 'var(--asvrf-ink)',
};

const badgeStyle = (type) => {
  let bg = 'var(--asvrf-panel)';
  let color = 'var(--asvrf-muted)';
  if (type === 'NVMe SSD' || type === 'SATA SSD') {
    bg = 'rgba(56, 189, 248, 0.15)';
    color = '#38bdf8';
  } else if (type === 'HDD') {
    bg = 'rgba(251, 146, 60, 0.15)';
    color = '#fb923c';
  } else if (type === 'USB flash drive') {
    bg = 'rgba(168, 85, 247, 0.15)';
    color = '#c084fc';
  }
  return {
    display: 'inline-block',
    padding: '4px 12px',
    borderRadius: '9999px',
    fontSize: '0.8rem',
    fontWeight: 600,
    background: bg,
    color: color,
    border: `1px solid ${color}40`,
  };
};

export default function DeviceDetails({ device, onClose }) {
  if (!device) return null;

  let parsedMetadata = null;
  if (device.raw_metadata) {
    try {
      parsedMetadata = typeof device.raw_metadata === 'string' ? JSON.parse(device.raw_metadata) : device.raw_metadata;
    } catch (e) {
      parsedMetadata = device.raw_metadata;
    }
  }

  return (
    <div style={modalOverlayStyle} onClick={onClose}>
      <div style={modalContentStyle} onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 24 }}>
          <div>
            <div style={{ fontSize: '0.8rem', color: '#38bdf8', textTransform: 'uppercase', letterSpacing: '0.15em' }}>
              Storage Device Characteristics
            </div>
            <h2 style={{ fontSize: '1.75rem', margin: '4px 0 8px 0', color: 'var(--asvrf-ink)' }}>
              {device.model && device.model !== 'Unknown' ? device.model : device.name}
            </h2>
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
              <span style={badgeStyle(device.device_type)}>{device.device_type || 'Unknown'}</span>
              <span style={{ fontSize: '0.85rem', color: 'var(--asvrf-muted)' }}>ID: {device.device_id}</span>
            </div>
          </div>
          <button
            onClick={onClose}
            style={{
              background: 'transparent',
              border: '1px solid var(--asvrf-line)',
              color: 'var(--asvrf-muted)',
              borderRadius: '50%',
              width: '36px',
              height: '36px',
              fontSize: '1.2rem',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            Ã—
          </button>
        </div>

        {/* Safety Banner */}
        <div
          style={{
            background: 'rgba(16, 185, 129, 0.1)',
            border: '1px solid rgba(16, 185, 129, 0.3)',
            borderRadius: '12px',
            padding: '12px 16px',
            marginBottom: '24px',
            display: 'flex',
            alignItems: 'center',
            gap: '12px',
          }}
        >
          <span style={{ color: '#10b981', fontSize: '1.2rem' }}>ðŸ›¡ï¸</span>
          <div style={{ fontSize: '0.85rem', color: '#a7f3d0' }}>
            <strong>Read-Only Inspection:</strong> Device metadata was safely extracted using system queries. No write, mount, or partition operations were performed.
          </div>
        </div>

        {/* Characteristics Grid */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16, marginBottom: 24 }}>
          <DetailItem label="Device Node Name" value={device.name} />
          <DetailItem
            label="Discovery Source"
            value={device.discovery_source === 'windows_powershell'
              ? 'Live Windows scan'
              : device.discovery_source === 'lsblk'
                ? 'Live Linux scan'
                : device.discovery_source === 'mock'
                  ? 'Mock data'
                  : device.discovery_source || 'Unknown'}
          />
          <DetailItem label="Manufacturer" value={device.manufacturer || 'Unknown'} />
          <DetailItem label="Capacity" value={device.capacity || 'Unknown'} highlight />
          <DetailItem label="Bus / Interface" value={device.interface || 'Unknown'} />
          <DetailItem label="Filesystem" value={device.filesystem || 'Unknown'} />
          <DetailItem label="Mount Point" value={device.mount_point || 'Unmounted'} />
          <DetailItem
            label="Read-Only Status"
            value={device.read_only ? 'Read-Only (RO)' : 'Read-Write (RW)'}
          />
          <DetailItem
            label="Reported Device Health"
            value={device.health_info || 'Unknown'}
            statusColor={/PASSED|GOOD|Health:\s*Healthy/i.test(device.health_info || '') ? '#34d399' : '#fbbf24'}
          />
        </div>

        {/* Technical Timestamps */}
        <div style={{ background: 'var(--asvrf-panel)', padding: '16px', borderRadius: '12px', marginBottom: '24px' }}>
          <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase', letterSpacing: '0.12em', marginBottom: '8px' }}>
            System Audit Log
          </div>
          <div style={{ fontSize: '0.85rem', color: 'var(--asvrf-ink)' }}>
            Internal ID: <code style={{ color: '#38bdf8' }}>{device.device_id}</code>
          </div>
          <div style={{ fontSize: '0.85rem', color: 'var(--asvrf-ink)', marginTop: '4px' }}>
            Scanned At: {device.scanned_at ? new Date(device.scanned_at).toLocaleString() : 'Just now'}
          </div>
        </div>

        {/* Raw Metadata JSON View */}
        {parsedMetadata && (
          <div>
            <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase', letterSpacing: '0.12em', marginBottom: '8px' }}>
              Raw Hardware Attributes
            </div>
            <pre
              style={{
                background: 'var(--asvrf-input)',
                border: '1px solid var(--asvrf-line)',
                borderRadius: '12px',
                padding: '16px',
                fontSize: '0.8rem',
                color: '#38bdf8',
                overflowX: 'auto',
                maxHeight: '200px',
              }}
            >
              {JSON.stringify(parsedMetadata, null, 2)}
            </pre>
          </div>
        )}

        <div style={{ marginTop: 24, textAlign: 'right' }}>
          <button
            onClick={onClose}
            style={{
              background: '#38bdf8',
              color: '#020617',
              border: 'none',
              borderRadius: '9999px',
              padding: '10px 24px',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            Close Details
          </button>
        </div>
      </div>
    </div>
  );
}

function DetailItem({ label, value, highlight, statusColor }) {
  return (
    <div style={{ background: 'var(--asvrf-panel)', padding: '14px', borderRadius: '12px', border: '1px solid var(--asvrf-line)' }}>
      <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase', letterSpacing: '0.1em' }}>{label}</div>
      <div
        style={{
          fontSize: highlight ? '1.2rem' : '0.95rem',
          fontWeight: highlight ? 700 : 500,
          color: statusColor || (highlight ? '#0284c7' : 'var(--asvrf-ink)'),
          marginTop: '4px',
          wordBreak: 'break-word',
        }}
      >
        {value || 'Unknown'}
      </div>
    </div>
  );
}


