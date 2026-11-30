import React, { useState } from 'react';
import Dashboard from './components/Dashboard';
import RiskReport from './components/RiskReport';
import StorageDevices from './components/StorageDevices';
import DeviceFingerprinting from './components/DeviceFingerprinting';

const appStyles = {
  minHeight: '100vh',
  background: 'radial-gradient(circle at top, #172554 0%, #020617 45%, #000000 100%)',
  color: '#e2e8f0',
  fontFamily: 'Inter, ui-sans-serif, system-ui, sans-serif',
  padding: '32px',
};

const tabButtonStyle = (isActive, activeColor = '#38bdf8') => ({
  padding: '12px 24px',
  borderRadius: '9999px',
  border: 'none',
  background: isActive ? activeColor : 'rgba(30, 41, 59, 0.7)',
  color: isActive ? '#020617' : '#94a3b8',
  fontWeight: 700,
  fontSize: '0.95rem',
  cursor: 'pointer',
  transition: 'all 0.2s ease',
  boxShadow: isActive ? `0 4px 14px ${activeColor}50` : 'none',
});

export default function App() {
  const [activeTab, setActiveTab] = useState('fingerprinting'); // Default to AI Fingerprinting module
  const [latestResult, setLatestResult] = useState(null);

  return (
    <div style={appStyles}>
      <div style={{ maxWidth: 1200, margin: '0 auto' }}>
        <header style={{ marginBottom: 24 }}>
          <p style={{ letterSpacing: '0.2em', textTransform: 'uppercase', color: '#38bdf8', margin: 0 }}>
            ASVRF Platform
          </p>
          <h1 style={{ fontSize: 'clamp(2.2rem, 5vw, 4.5rem)', lineHeight: 1.05, margin: '12px 0' }}>
            Storage verification, AI fingerprinting, and risk in one console.
          </h1>
          <p style={{ maxWidth: 720, color: '#cbd5e1', fontSize: '1.05rem' }}>
            Adaptive Storage Verification & Recovery Framework console for device detection, AI classification, and verification.
          </p>

          {/* Module Navigation Tabs */}
          <div style={{ display: 'flex', gap: 12, marginTop: 24, flexWrap: 'wrap' }}>
            <button
              onClick={() => setActiveTab('fingerprinting')}
              style={tabButtonStyle(activeTab === 'fingerprinting', '#c084fc')}
            >
              🤖 AI Fingerprinting (Module 2)
            </button>
            <button
              onClick={() => setActiveTab('devices')}
              style={tabButtonStyle(activeTab === 'devices', '#38bdf8')}
            >
              💻 Storage Devices (Module 1)
            </button>
            <button
              onClick={() => setActiveTab('dashboard')}
              style={tabButtonStyle(activeTab === 'dashboard', '#34d399')}
            >
              📊 Verification Dashboard
            </button>
          </div>
        </header>

        {activeTab === 'fingerprinting' && <DeviceFingerprinting />}

        {activeTab === 'devices' && <StorageDevices />}

        {activeTab === 'dashboard' && (
          <>
            <Dashboard onVerified={setLatestResult} />
            <div style={{ height: 20 }} />
            <RiskReport result={latestResult} />
          </>
        )}
      </div>
    </div>
  );
}
