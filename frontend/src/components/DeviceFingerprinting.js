import React, { useEffect, useState } from 'react';
import deviceService from '../services/deviceService';
import fingerprintService from '../services/fingerprintService';
import FingerprintResult from './FingerprintResult';
import FingerprintHistory from './FingerprintHistory';

const panelStyle = {
  background: 'rgba(15, 23, 42, 0.72)',
  border: '1px solid rgba(148, 163, 184, 0.18)',
  borderRadius: 20,
  padding: 24,
  boxShadow: '0 20px 60px rgba(0, 0, 0, 0.35)',
  backdropFilter: 'blur(12px)',
};

export default function DeviceFingerprinting() {
  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState('');
  const [activeResult, setActiveResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState('');

  const loadData = async () => {
    try {
      const [devList, histRes] = await Promise.all([
        deviceService.fetchDevices(),
        fingerprintService.getFingerprintHistory(),
      ]);

      const devArray = Array.isArray(devList) ? devList : [];
      setDevices(devArray);
      if (devArray.length > 0 && !selectedDeviceId) {
        setSelectedDeviceId(devArray[0].device_id);
      }

      setHistory(histRes?.history || []);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load initial fingerprinting data.');
    } finally {
      setInitialLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handlePredict = async () => {
    if (!selectedDeviceId) return;
    setLoading(true);
    setError('');

    try {
      const result = await fingerprintService.predictFingerprint(selectedDeviceId);
      setActiveResult(result);
      // Refresh prediction history list
      const histRes = await fingerprintService.getFingerprintHistory();
      setHistory(histRes?.history || []);
    } catch (err) {
      setError(err?.response?.data?.detail || 'AI Fingerprint classification request failed.');
    } finally {
      setLoading(false);
    }
  };

  const selectedDevice = devices.find((d) => d.device_id === selectedDeviceId);

  return (
    <section style={{ ...panelStyle, display: 'grid', gap: 24 }}>
      {/* Header */}
      <div>
        <p style={{ letterSpacing: '0.15em', textTransform: 'uppercase', color: '#38bdf8', margin: 0, fontSize: '0.8rem', fontWeight: 700 }}>
          Module 2: AI Classification & Fingerprinting
        </p>
        <h2 style={{ fontSize: '1.8rem', margin: '4px 0 8px 0', color: '#f8fafc' }}>
          Adaptive Storage Device Fingerprinting
        </h2>
        <p style={{ color: '#cbd5e1', fontSize: '0.95rem', margin: 0, maxWidth: 800 }}>
          Employs a Random Forest Classifier model to predict storage device hardware categories using technical characteristics collected by Module 1. Reports confidence metrics and flags metadata uncertainty.
        </p>
      </div>

      {/* Target Device Selector & Run Trigger */}
      <div style={{ background: 'rgba(30, 41, 59, 0.6)', padding: 20, borderRadius: 16, border: '1px solid rgba(148, 163, 184, 0.15)' }}>
        <div style={{ fontSize: '0.8rem', color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.12em', fontWeight: 600, marginBottom: 12 }}>
          Select Target Storage Device from Module 1
        </div>

        <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
          <select
            value={selectedDeviceId}
            onChange={(e) => setSelectedDeviceId(e.target.value)}
            disabled={initialLoading || devices.length === 0}
            style={{
              flex: 1,
              minWidth: 280,
              padding: '12px 16px',
              borderRadius: '12px',
              border: '1px solid rgba(148, 163, 184, 0.25)',
              background: 'rgba(15, 23, 42, 0.95)',
              color: '#e2e8f0',
              fontSize: '0.95rem',
              outline: 'none',
              cursor: 'pointer',
            }}
          >
            {devices.length > 0 ? (
              devices.map((d) => (
                <option key={d.id || d.device_id} value={d.device_id}>
                  [{d.device_id}] {d.model && d.model !== 'Unknown' ? d.model : d.name} ({d.capacity} - {d.device_type})
                </option>
              ))
            ) : (
              <option value="">No devices available. Please scan devices in Module 1 first.</option>
            )}
          </select>

          <button
            onClick={handlePredict}
            disabled={loading || !selectedDeviceId}
            style={{
              border: 'none',
              borderRadius: 999,
              padding: '12px 26px',
              background: loading ? '#334155' : 'linear-gradient(135deg, #a855f7 0%, #7e22ce 100%)',
              color: '#ffffff',
              fontWeight: 700,
              fontSize: '0.95rem',
              cursor: loading || !selectedDeviceId ? 'not-allowed' : 'pointer',
              boxShadow: '0 4px 14px rgba(168, 85, 247, 0.4)',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            {loading ? 'Classifying Features...' : 'Run AI Fingerprint'}
          </button>
        </div>

        {selectedDevice && (
          <div style={{ marginTop: 14, fontSize: '0.85rem', color: '#94a3b8', display: 'flex', gap: 16, flexWrap: 'wrap' }}>
            <span>Target Node: <strong style={{ color: '#38bdf8' }}>{selectedDevice.name}</strong></span>
            <span>Interface: <strong style={{ color: '#e2e8f0' }}>{selectedDevice.interface}</strong></span>
            <span>Filesystem: <strong style={{ color: '#e2e8f0' }}>{selectedDevice.filesystem}</strong></span>
            <span>Read-Only: <strong style={{ color: '#e2e8f0' }}>{selectedDevice.read_only ? 'Yes' : 'No'}</strong></span>
          </div>
        )}
      </div>

      {/* Error state */}
      {error && (
        <div style={{ background: 'rgba(239, 68, 68, 0.15)', border: '1px solid rgba(239, 68, 68, 0.4)', color: '#fca5a5', padding: '12px 16px', borderRadius: 12 }}>
          Error: {error}
        </div>
      )}

      {/* Active Fingerprint Result Card */}
      {activeResult && <FingerprintResult result={activeResult} />}

      {/* Prediction History Table */}
      <FingerprintHistory history={history} />
    </section>
  );
}


