import React, { useEffect, useState } from 'react';
import deviceService from '../services/deviceService';
import fingerprintService from '../services/fingerprintService';

const panelStyle = {
  background: 'var(--asvrf-surface)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: 'var(--asvrf-radius)',
  padding: 24,
  boxShadow: 'var(--asvrf-shadow)',
  color: 'var(--asvrf-ink)',
};

export default function DeviceFingerprinting() {
  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState('');
  const [activeResult, setActiveResult] = useState(null);
  const [loadingAction, setLoadingAction] = useState('');
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState('');

  const refreshLiveDevices = async () => {
    setLoadingAction('scan');
    setError('');
    try {
      const [scanResult, recordsResult] = await Promise.allSettled([
        deviceService.scanDevices({ use_mock: false }),
        deviceService.fetchDevices(),
      ]);
      const hostDevices = scanResult.status === 'fulfilled'
        ? (scanResult.value?.devices || []).filter(
          (device) => ['windows_powershell', 'lsblk'].includes(device.discovery_source)
        )
        : [];
      const registeredClientDevices = recordsResult.status === 'fulfilled'
        ? recordsResult.value.filter((device) => device.discovery_source === 'client_local_agent')
        : [];
      const devicesById = new Map(
        [...registeredClientDevices, ...hostDevices].map((device) => [device.device_id, device])
      );
      const liveDevices = [...devicesById.values()];
      setDevices(liveDevices);
      setSelectedDeviceId((current) => (
        liveDevices.some((device) => device.device_id === current)
          ? current
          : liveDevices[0]?.device_id || ''
      ));
      setActiveResult(null);
      if (recordsResult.status === 'rejected' && scanResult.status === 'rejected') {
        throw recordsResult.reason;
      }
      if (!liveDevices.length) {
        setError(
          scanResult.status === 'rejected'
            ? scanResult.reason?.response?.data?.detail || scanResult.reason?.message || 'Live device scan failed.'
            : scanResult.value?.message || 'No devices available. Register a USB drive in Device Management first.',
        );
      }
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load registered storage devices.');
    } finally {
      setInitialLoading(false);
      setLoadingAction('');
    }
  };

  useEffect(() => {
    refreshLiveDevices();
  }, []);

  const handleCreateProfile = async () => {
    if (!selectedDeviceId) return;
    setLoadingAction('profile');
    setError('');

    try {
      const result = await fingerprintService.createMetadataProfile(selectedDeviceId, selectedDevice);
      setActiveResult(result);
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Live metadata profile request failed.');
    } finally {
      setLoadingAction('');
    }
  };

  const selectedDevice = devices.find((d) => d.device_id === selectedDeviceId);
  const buttonStyle = {
    border: 'none',
    borderRadius: 999,
    padding: '12px 22px',
    color: '#ffffff',
    fontWeight: 700,
    fontSize: '0.95rem',
    cursor: loadingAction || !selectedDeviceId ? 'not-allowed' : 'pointer',
    background: loadingAction ? '#475569' : 'linear-gradient(135deg, #0891b2 0%, #0f766e 100%)',
    opacity: loadingAction || !selectedDeviceId ? 0.7 : 1,
  };

  return (
    <section style={{ ...panelStyle, display: 'grid', gap: 24 }}>
      <div>
        <p style={{ letterSpacing: '0.15em', textTransform: 'uppercase', color: '#38bdf8', margin: 0, fontSize: '0.8rem', fontWeight: 700 }}>
          Module 2: Live Metadata Fingerprinting
        </p>
        <h2 style={{ fontSize: '1.8rem', margin: '4px 0 8px 0', color: 'var(--asvrf-ink)' }}>
          Observed Device Metadata Profile
        </h2>
        <p style={{ color: 'var(--asvrf-muted)', fontSize: '0.95rem', margin: 0, maxWidth: 800 }}>
          Creates a reproducible SHA-256 digest of normalized inventory metadata. Register a local USB drive from Device Management to include it here. Client-reported records are not independently verified by the hosted API; this is not a content hash, device-authenticity proof, or validated machine-learning conclusion.
        </p>
      </div>

      <div style={{ background: 'var(--asvrf-panel)', padding: 20, borderRadius: 16, border: '1px solid var(--asvrf-line)' }}>
        <div style={{ fontSize: '0.8rem', color: 'var(--asvrf-muted)', textTransform: 'uppercase', letterSpacing: '0.12em', fontWeight: 600, marginBottom: 12 }}>
          Select a device from a live scan or registered local USB inventory
        </div>

        <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
          <select
            value={selectedDeviceId}
            onChange={(e) => {
              setSelectedDeviceId(e.target.value);
              setActiveResult(null);
            }}
            disabled={initialLoading || devices.length === 0}
            style={{
              flex: 1,
              minWidth: 280,
              padding: '12px 16px',
              borderRadius: '12px',
              border: '1px solid var(--asvrf-line)',
              background: 'var(--asvrf-input)',
              color: 'var(--asvrf-ink)',
              fontSize: '0.95rem',
              outline: 'none',
              cursor: 'pointer',
            }}
          >
            {devices.length > 0 ? (
              devices.map((d) => (
                <option key={d.id || d.device_id} value={d.device_id}>
                  [{d.device_id}] {d.model && d.model !== 'Unknown' ? d.model : d.name} ({d.capacity} · {d.device_type})
                </option>
              ))
            ) : (
              <option value="">No devices available. Register a USB drive in Device Management.</option>
            )}
          </select>

          <button
            type="button"
            onClick={refreshLiveDevices}
            disabled={Boolean(loadingAction)}
            style={{ ...buttonStyle, background: 'var(--asvrf-input)', color: 'var(--asvrf-ink)', border: '1px solid var(--asvrf-line)' }}
          >
            {loadingAction === 'scan' ? 'Refreshing...' : 'Refresh devices'}
          </button>
          <button
            type="button"
            onClick={handleCreateProfile}
            disabled={Boolean(loadingAction) || !selectedDeviceId}
            style={buttonStyle}
          >
            {loadingAction === 'profile' ? 'Creating profile...' : 'Create metadata fingerprint'}
          </button>
        </div>

        {devices.some((device) => device.discovery_source === 'client_local_agent') && (
          <p className="workflow-help">
            Client-reported USB inventory can be profiled and used in case documentation, but it is not independently verified and cannot authorize physical erasure.
          </p>
        )}

        {selectedDevice && (
          <div style={{ marginTop: 14, fontSize: '0.85rem', color: 'var(--asvrf-muted)', display: 'flex', gap: 16, flexWrap: 'wrap' }}>
            <span>Target Node: <strong style={{ color: '#38bdf8' }}>{selectedDevice.name}</strong></span>
            <span>Interface: <strong style={{ color: 'var(--asvrf-ink)' }}>{selectedDevice.interface}</strong></span>
            <span>Filesystem: <strong style={{ color: 'var(--asvrf-ink)' }}>{selectedDevice.filesystem}</strong></span>
            <span>Drive write-protected (OS-reported): <strong style={{ color: 'var(--asvrf-ink)' }}>{selectedDevice.read_only ? 'Yes' : 'No'}</strong></span>
            <span>Scan source: <strong style={{ color: 'var(--asvrf-ink)' }}>{selectedDevice.discovery_source}</strong></span>
            <span>Last scan: <strong style={{ color: 'var(--asvrf-ink)' }}>{selectedDevice.scanned_at || 'Unavailable'}</strong></span>
          </div>
        )}
      </div>

      {error && (
        <div role="alert" style={{ background: 'var(--asvrf-panel)', border: '1px solid #ef4444', color: 'var(--asvrf-ink)', padding: '12px 16px', borderRadius: 12 }}>
          {error}
        </div>
      )}

      {activeResult && (
        <section aria-label="Live metadata profile" style={{ background: 'var(--asvrf-panel)', padding: 20, borderRadius: 16, border: '1px solid var(--asvrf-line)', display: 'grid', gap: 16 }}>
          <div>
            <h3 style={{ margin: 0, color: 'var(--asvrf-ink)' }}>Live metadata fingerprint</h3>
            <p style={{ margin: '6px 0 0', color: 'var(--asvrf-muted)' }}>
              Browser-generated from selected inventory metadata · captured {activeResult.captured_at}
            </p>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 10 }}>
            {Object.entries(activeResult.attributes || {}).map(([key, value]) => (
              <div key={key} style={{ border: '1px solid var(--asvrf-line)', borderRadius: 10, padding: 12 }}>
                <div style={{ color: 'var(--asvrf-muted)', fontSize: '0.78rem', textTransform: 'uppercase' }}>{key.replace(/_/g, ' ')}</div>
                <div style={{ color: 'var(--asvrf-ink)', overflowWrap: 'anywhere', marginTop: 4 }}>
                  {typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value ?? 'Unknown')}
                </div>
              </div>
            ))}
          </div>
          <div>
            <div style={{ color: 'var(--asvrf-muted)', fontSize: '0.8rem', marginBottom: 6 }}>SHA-256 · normalized inventory metadata only</div>
            <code style={{ display: 'block', color: 'var(--asvrf-ink)', overflowWrap: 'anywhere', padding: 12, borderRadius: 10, background: 'var(--asvrf-input)' }}>
              {activeResult.metadata_sha256}
            </code>
          </div>
          <ul style={{ color: 'var(--asvrf-muted)', margin: 0, paddingLeft: 20 }}>
            {(activeResult.limitations || []).map((limitation) => <li key={limitation}>{limitation}</li>)}
          </ul>
        </section>
      )}
    </section>
  );
}


