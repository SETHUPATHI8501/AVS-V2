import React, { useEffect, useState } from 'react';
import deviceService from '../services/deviceService';
import DeviceTable from './DeviceTable';
import DeviceDetails from './DeviceDetails';
import LocalUsbScanner from './LocalUsbScanner';

const panelStyle = {
  background: 'var(--asvrf-surface)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: 'var(--asvrf-radius)',
  padding: 24,
  boxShadow: 'var(--asvrf-shadow)',
  color: 'var(--asvrf-ink)',
};

export default function StorageDevices() {
  const [devices, setDevices] = useState([]);
  const [selectedDevice, setSelectedDevice] = useState(null);
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [useMock, setUseMock] = useState(false);
  const [notification, setNotification] = useState(null); // { type: 'success'|'warning'|'error', message: '' }

  const loadDevices = async () => {
    try {
      const records = await deviceService.fetchDevices();
      setDevices(Array.isArray(records) ? records : []);
    } catch (err) {
      setNotification({
        type: 'error',
        message: err?.response?.data?.detail || 'Failed to retrieve storage device records from database.',
      });
    } finally {
      setInitialLoading(false);
    }
  };

  useEffect(() => {
    loadDevices();
  }, []);

  const handleScan = async () => {
    setLoading(true);
    setNotification(null);

    try {
      const response = await deviceService.scanDevices({ use_mock: useMock });
      const scannedDevices = response.devices || [];
      const scannedIds = new Set(scannedDevices.map((device) => device.device_id));
      setDevices((current) => [
        ...current.filter(
          (device) => device.discovery_source === 'client_local_agent'
            && !scannedIds.has(device.device_id),
        ),
        ...scannedDevices,
      ]);

      if (!response.platform_supported) {
        setNotification({
          type: 'warning',
          message: response.message || 'Native storage scanning is unavailable on this host. No mock devices were substituted.',
        });
      } else {
        setNotification({
          type: 'success',
          message: response.message || `Scan completed successfully. Discovered ${response.count} device(s).`,
        });
      }
    } catch (err) {
      setNotification({
        type: 'error',
        message: err?.response?.data?.detail || 'Storage device scan command failed.',
      });
    } finally {
      setLoading(false);
    }
  };

  // Metrics summary
  const totalCount = devices.length;
  const activeCount = devices.filter((d) => d.status === 'active').length;
  const healthyCount = devices.filter((d) => /PASSED|GOOD|Health:\s*Healthy/i.test(d.health_info || '')).length;
  const readOnlyCount = devices.filter((d) => d.read_only).length;

  return (
    <section style={{ ...panelStyle, display: 'grid', gap: 24 }}>
      {/* Header & Main Actions */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 16 }}>
        <div>
          <p style={{ letterSpacing: '0.15em', textTransform: 'uppercase', color: '#38bdf8', margin: 0, fontSize: '0.8rem', fontWeight: 700 }}>
            Module 1: Hardware Identification
          </p>
          <h2 style={{ fontSize: '1.8rem', margin: '4px 0 0 0', color: 'var(--asvrf-ink)' }}>Connected Storage Devices</h2>
          <p style={{ color: 'var(--asvrf-muted)', fontSize: '0.85rem', margin: '8px 0 0', maxWidth: 700 }}>
            Use the local scanner below to detect USB drives attached to this computer. The hosted API can only scan devices attached to its own host.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.85rem', color: 'var(--asvrf-muted)', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={useMock}
              onChange={(e) => setUseMock(e.target.checked)}
              style={{ accentColor: '#38bdf8', cursor: 'pointer' }}
            />
            Force Mock Mode
          </label>

          <button
            onClick={loadDevices}
            disabled={loading}
            style={{
              borderRadius: 999,
              padding: '10px 18px',
              border: '1px solid var(--asvrf-line)',
              background: 'var(--asvrf-panel)',
              color: 'var(--asvrf-ink)',
              fontWeight: 600,
              fontSize: '0.85rem',
              cursor: loading ? 'wait' : 'pointer',
            }}
          >
            Refresh Records
          </button>

          <button
            onClick={handleScan}
            disabled={loading}
            style={{
              border: 'none',
              borderRadius: 999,
              padding: '10px 22px',
              background: loading ? '#334155' : 'linear-gradient(135deg, #38bdf8 0%, #0284c7 100%)',
              color: '#020617',
              fontWeight: 700,
              fontSize: '0.9rem',
              cursor: loading ? 'wait' : 'pointer',
              boxShadow: '0 4px 14px rgba(56, 189, 248, 0.3)',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            {loading ? (
              <>
                <span className="spinner" style={{ animation: 'spin 1s linear infinite' }} /> Scanning API Host...
              </>
            ) : (
              <>Scan API Host Devices</>
            )}
          </button>
        </div>
      </div>

      {/* Notifications Banner */}
      {notification && (
        <div
          style={{
            padding: '12px 18px',
            borderRadius: '14px',
            fontSize: '0.9rem',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            background:
              notification.type === 'success'
                ? 'rgba(16, 185, 129, 0.15)'
                : notification.type === 'warning'
                ? 'rgba(245, 158, 11, 0.15)'
                : 'rgba(239, 68, 68, 0.15)',
            border:
              notification.type === 'success'
                ? '1px solid rgba(16, 185, 129, 0.4)'
                : notification.type === 'warning'
                ? '1px solid rgba(245, 158, 11, 0.4)'
                : '1px solid rgba(239, 68, 68, 0.4)',
            color:
              notification.type === 'success'
                ? '#34d399'
                : notification.type === 'warning'
                ? '#fbbf24'
                : '#fca5a5',
          }}
        >
          <div>
            <strong>
              {notification.type === 'success'
                ? 'Scan Complete: '
                : notification.type === 'warning'
                ? 'Hardware Note: '
                : 'Error: '}
            </strong>
            {notification.message}
          </div>
          <button
            onClick={() => setNotification(null)}
            style={{ background: 'transparent', border: 'none', color: 'inherit', cursor: 'pointer', fontSize: '1.1rem' }}
          >
            ×
          </button>
        </div>
      )}

      {/* Summary Metric Cards */}
      <div style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
        <MetricCard label="Total Devices" value={initialLoading ? '...' : totalCount} subtext="Stored in Database" />
        <MetricCard label="Active Status" value={initialLoading ? '...' : activeCount} subtext="Connected Targets" color="#38bdf8" />
        <MetricCard label="Healthy Status" value={initialLoading ? '...' : healthyCount} subtext="Reported device health" color="#34d399" />
        <MetricCard label="Read-Only Targets" value={initialLoading ? '...' : readOnlyCount} subtext="Protected Write-Block" color="#c084fc" />
      </div>

      <LocalUsbScanner onRegistered={loadDevices} />

      {/* Device Table Component */}
      <DeviceTable devices={devices} onSelectDevice={setSelectedDevice} />

      {/* Device Details Modal */}
      {selectedDevice && (
        <DeviceDetails device={selectedDevice} onClose={() => setSelectedDevice(null)} />
      )}
    </section>
  );
}

function MetricCard({ label, value, subtext, color = 'var(--asvrf-ink)' }) {
  return (
    <div style={{ padding: 18, borderRadius: 16, background: 'var(--asvrf-panel)', border: '1px solid var(--asvrf-line)' }}>
      <div style={{ color: 'var(--asvrf-muted)', fontSize: 11, textTransform: 'uppercase', letterSpacing: '0.14em', fontWeight: 600 }}>{label}</div>
      <div style={{ fontSize: '1.8rem', fontWeight: 700, marginTop: 4, color }}>{value}</div>
      <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)', marginTop: 2 }}>{subtext}</div>
    </div>
  );
}




