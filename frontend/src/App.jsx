import React, { useEffect, useState } from 'react';

import LandingPage from './components/LandingPage';
import ShieldIcon from './components/ShieldIcon';
import Dashboard from './components/Dashboard';
import RiskReport from './components/RiskReport';
import StorageDevices from './components/StorageDevices';
import DeviceFingerprinting from './components/DeviceFingerprinting';
import CaseWorkflow from './components/CaseWorkflow';
import ResearchBenchmarks from './components/ResearchBenchmarks';
import CertificateDownloadButton from './components/CertificateDownloadButton';
import { ChangePassword, SignIn, UserManagement } from './components/Authentication';

import workflowService from './services/workflowService';
import client, { setAccessToken } from './api';

const MODULES = [
  { id: 'dashboard', number: '01', label: 'Dashboard', group: 'OPERATIONS' },
  { id: 'devices', number: '02', label: 'Device Management', group: 'OPERATIONS' },
  { id: 'fingerprinting', number: '03', label: 'Forensic Fingerprinting', group: 'ANALYSIS' },
  { id: 'workflow', number: '04', label: 'Case Workflow', group: 'ANALYSIS' },
  { id: 'risk', number: '05', label: 'Risk Assessment', group: 'ANALYSIS' },
  { id: 'research', number: '06', label: 'Research & Benchmarks', group: 'GOVERNANCE' },
  { id: 'certificates', number: '07', label: 'Certificates', group: 'GOVERNANCE' },
  { id: 'settings', number: '08', label: 'Settings & Audit Logs', group: 'GOVERNANCE' },
];

const moduleDescriptions = {
  dashboard: 'Platform overview and verification activity.',
  devices: 'Storage device inventory and device inspection.',
  fingerprinting: 'Observed device metadata profiles and documented limitations.',
  workflow: 'Case creation, policy planning, sanitization and verification.',
  risk: 'Recovery-risk results and verification evidence.',
  research: 'Research metrics, model comparisons and dataset provenance.',
  certificates: 'Issued governance certificates and case records.',
  settings: 'Interface preferences and recorded audit events.',
};

function collectionFrom(response) {
  if (Array.isArray(response)) return response;
  if (Array.isArray(response?.items)) return response.items;
  if (Array.isArray(response?.cases)) return response.cases;
  if (Array.isArray(response?.events)) return response.events;
  if (Array.isArray(response?.data)) return response.data;
  return [];
}

async function signOut() {
  try {
    await client.post('/auth/logout');
  } catch (error) {
    if (error.response?.status !== 401) {
      setRecordsError('The session could not be revoked by the server. It has been cleared from this browser.');
    }
  } finally {
    setAccessToken(null);
    setAuthUser(null);
    setShowLanding(true);
  }
}

function readable(value) {
  if (value === null || value === undefined || value === '') return 'Not available';
  if (typeof value === 'object') return JSON.stringify(value, null, 2);
  return String(value);
}

function App() {
  const [authUser, setAuthUser] = useState(null);
  const [showLanding, setShowLanding] = useState(true);
  const [activeTab, setActiveTab] = useState('dashboard');
  const [latestResult, setLatestResult] = useState(null);
  const [compactMode, setCompactMode] = useState(false);
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem('asvrf-theme') || 'dark';
    } catch {
      return 'dark';
    }
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      localStorage.setItem('asvrf-theme', theme);
    } catch {
      // Theme remains available for the current session.
    }
  }, [theme]);

  const toggleTheme = () => {
    setTheme((current) => current === 'dark' ? 'light' : 'dark');
  };

  const [cases, setCases] = useState([]);
  const [selectedCaseId, setSelectedCaseId] = useState('');
  const [caseBundle, setCaseBundle] = useState(null);
  const [auditEvents, setAuditEvents] = useState([]);

  const [recordsLoading, setRecordsLoading] = useState(false);
  const [recordsError, setRecordsError] = useState('');

  const activeModule = MODULES.find((item) => item.id === activeTab);
  const roleModules = {
    admin: MODULES.map((item) => item.id),
    operator: ['dashboard', 'devices', 'fingerprinting', 'workflow', 'risk', 'research', 'certificates', 'settings'],
    approver: ['dashboard', 'devices', 'fingerprinting', 'workflow', 'risk', 'research', 'certificates', 'settings'],
    auditor: ['dashboard', 'devices', 'fingerprinting', 'risk', 'research', 'certificates', 'settings'],
  };
  const visibleModules = MODULES.filter((item) => roleModules[authUser?.role]?.includes(item.id));
  const canViewAudit = authUser?.role === 'admin' || authUser?.role === 'auditor';

  useEffect(() => {
    function handleUnauthorized() {
      setAccessToken(null);
      setAuthUser(null);
      setShowLanding(true);
    }

    window.addEventListener('asvrf:unauthorized', handleUnauthorized);
    return () => window.removeEventListener('asvrf:unauthorized', handleUnauthorized);
  }, []);

  useEffect(() => {
    if (visibleModules.length > 0 && !visibleModules.some((item) => item.id === activeTab)) {
      setActiveTab(visibleModules[0].id);
    }
  }, [authUser, activeTab]);

  useEffect(() => {
    if (showLanding) return;

    if (activeTab !== 'certificates' && activeTab !== 'settings' && activeTab !== 'risk') return;

    let cancelled = false;

    async function loadCases() {
      setRecordsLoading(true);
      setRecordsError('');

      try {
        const response = await workflowService.listCases();
        if (cancelled) return;

        const rows = collectionFrom(response);
        setCases(rows);

        if (!selectedCaseId && rows.length > 0) {
          setSelectedCaseId(String(rows[0].case_id));
        }
      } catch (error) {
        if (!cancelled) {
          setRecordsError(
            error?.response?.data?.detail || 'Unable to retrieve case records.'
          );
        }
      } finally {
        if (!cancelled) setRecordsLoading(false);
      }
    }

    loadCases();

    return () => {
      cancelled = true;
    };
  }, [showLanding, activeTab]);

  useEffect(() => {
    if (
      showLanding ||
      (activeTab !== 'certificates' && activeTab !== 'risk') ||
      !selectedCaseId
    ) {
      setCaseBundle(null);
      return;
    }

    let cancelled = false;

    async function loadCertificate() {
      setRecordsLoading(true);
      setRecordsError('');
      setCaseBundle(null);

      try {
        const response = await workflowService.getCaseBundle(selectedCaseId);
        if (!cancelled) setCaseBundle(response);
      } catch (error) {
        if (!cancelled) {
          setRecordsError(
            error?.response?.data?.detail || 'Unable to retrieve this case bundle.'
          );
        }
      } finally {
        if (!cancelled) setRecordsLoading(false);
      }
    }

    loadCertificate();

    return () => {
      cancelled = true;
    };
  }, [showLanding, activeTab, selectedCaseId]);

  useEffect(() => {
    if (showLanding || activeTab !== 'settings' || !canViewAudit) return;

    let cancelled = false;

    async function loadAuditEvents() {
      setRecordsLoading(true);
      setRecordsError('');

      try {
        const response = await workflowService.getAuditEvents();
        if (!cancelled) setAuditEvents(collectionFrom(response));
      } catch (error) {
        if (!cancelled) {
          setRecordsError(
            error?.response?.data?.detail || 'Unable to retrieve audit events.'
          );
        }
      } finally {
        if (!cancelled) setRecordsLoading(false);
      }
    }

    loadAuditEvents();

    return () => {
      cancelled = true;
    };
  }, [showLanding, activeTab, canViewAudit]);

  if (!authUser) {
    return <SignIn onAuthenticated={(user) => {
      setAuthUser(user);
      setShowLanding(true);
      setActiveTab('dashboard');
    }} />;
  }

  if (showLanding) {
    return <LandingPage onEnter={() => setShowLanding(false)} />;
  }

  function navigateTo(moduleId) {
    setActiveTab(moduleId);
    setRecordsError('');
  }

  function renderModule() {
    switch (activeTab) {
      case 'dashboard':
        return <Dashboard onVerified={setLatestResult} />;

      case 'devices':
        return <StorageDevices />;

      case 'fingerprinting':
        return <DeviceFingerprinting />;

      case 'workflow':
        return <CaseWorkflow role={authUser.role} actor={authUser.username} />;

      case 'risk':
        return (
          <section className="workspace-panel">
            <div className="panel-heading">
              <div>
                <h2>Risk Assessment</h2>
                <p className="muted-text">
                  EAFRA results recorded for a selected case.
                </p>
              </div>
              <span className="status-pill">Evidence view</span>
            </div>
            {recordsLoading && <p className="muted-text">Loading case risk assessments...</p>}
            {recordsError && <p className="module-error">{recordsError}</p>}
            {!recordsLoading && !recordsError && cases.length > 0 && (
              <label className="record-selector">
                <span>Select case</span>
                <select
                  className="form-control"
                  value={selectedCaseId}
                  onChange={(event) => setSelectedCaseId(event.target.value)}
                >
                  {cases.map((item) => (
                    <option key={item.case_id} value={item.case_id}>
                      {item.title || `Case ${item.case_id}`} — ID {item.case_id} · {item.status}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {!recordsLoading && !recordsError && caseBundle?.risk_assessment && (
              <RiskReport result={caseBundle} />
            )}
            {!recordsLoading && !recordsError && caseBundle && !caseBundle.risk_assessment && (
              <div className="empty-record">
                No risk assessment is recorded for this case yet. Complete its evidence stage and run risk assessment in Case Workflow.
              </div>
            )}
            {!recordsLoading && !recordsError && cases.length === 0 && latestResult && (
              <RiskReport result={latestResult} />
            )}
            {!recordsLoading && !recordsError && cases.length === 0 && !latestResult && (
              <p className="muted-text">
                No case records or risk assessments are available yet. Complete a case workflow to populate this view.
              </p>
            )}
          </section>
        );

      case 'research':
        return <ResearchBenchmarks />;

      case 'certificates':
        return renderCertificates();

      case 'settings':
        return renderSettings();

      default:
        return <Dashboard onVerified={setLatestResult} />;
    }
  }

  function renderCertificates() {
    const certificate = caseBundle?.certificate;
    const unmarkedManifestRecord = Boolean(caseBundle?.evidence_items?.some((item) => (
      String(item.source_path || '').startsWith('evidence://') &&
      (
        item.tool_name !== 'asvrf-simulated-manifest' ||
        item.hash_verified !== false ||
        Number(item.coverage_pct) !== 0
      )
    )));

    return (
      <section className="workspace-panel">
        <div className="panel-heading">
          <div>
            <h2>Certificate Records</h2>
            <p className="muted-text">
              Select a case to download its certificate as a PDF.
            </p>
          </div>
          <span className="status-pill">Read only</span>
        </div>

        <label className="record-selector">
          <span>Select case</span>
          <select
            className="form-control"
            value={selectedCaseId}
            onChange={(event) => setSelectedCaseId(event.target.value)}
          >
            <option value="">Choose a case</option>
            {cases.map((item) => (
              <option key={item.case_id} value={item.case_id}>
                {item.title || `Case ${item.case_id}`} — ID {item.case_id}
              </option>
            ))}
          </select>
        </label>

        {recordsLoading && <p className="muted-text">Loading case records...</p>}
        {recordsError && <p className="module-error">{recordsError}</p>}

        {!recordsLoading && selectedCaseId && caseBundle && (
          certificate ? (
            <div className="record-detail">
              <div className="record-status">
                <span className="status-pill">Certificate record found</span>
                <span className="muted-text">
                  {certificate.certificate_id || certificate.id || 'Certificate'}
                </span>
              </div>

              {unmarkedManifestRecord && (
                <div className="module-error" role="alert">
                  Demo only: the evidence is a generated manifest, no media was read, and sanitization was not verified.
                </div>
              )}
              <CertificateDownloadButton certificate={certificate} caseBundle={caseBundle} />
              <p className="muted-text">The complete certificate report is provided in the downloaded PDF.</p>
            </div>
          ) : (
            <div className="empty-record">
              No certificate is recorded in the selected case bundle.
              Certificate issuance remains part of the Case Workflow.
            </div>
          )
        )}

        {!recordsLoading && !selectedCaseId && !recordsError && (
          <div className="empty-record">No case records are available to select.</div>
        )}
      </section>
    );
  }

  function renderSettings() {
    return (
      <div className="settings-layout">
        <ChangePassword />
        {authUser.role === 'admin' && <UserManagement />}
        <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h2>Interface Preferences</h2>
              <p className="muted-text">
                These preferences affect only the current frontend session.
              </p>
            </div>
          </div>

          <div className="preference-row">
            <div>
              <strong>Compact workspace spacing</strong>
              <p className="muted-text">
                Reduce spacing in the application workspace.
              </p>
            </div>
            <label className="toggle-control">
              <input
                type="checkbox"
                checked={compactMode}
                onChange={(event) => setCompactMode(event.target.checked)}
              />
              <span>{compactMode ? 'Enabled' : 'Disabled'}</span>
            </label>
          </div>

          <p className="preference-note">
            These are presentation preferences only. They do not change
            backend policies, sanitization settings, model parameters, or
            storage-device behavior.
          </p>
        </section>

        {canViewAudit && <section className="workspace-panel">
          <div className="panel-heading">
            <div>
              <h2>Audit Logs</h2>
              <p className="muted-text">
                Events returned by the backend audit endpoint.
              </p>
            </div>
            <span className="status-pill">Backend records</span>
          </div>

          {recordsLoading && <p className="muted-text">Loading audit events...</p>}
          {recordsError && <p className="module-error">{recordsError}</p>}

          {!recordsLoading && !recordsError && auditEvents.length === 0 && (
            <div className="empty-record">No audit events were returned.</div>
          )}

          {auditEvents.length > 0 && (
            <div className="audit-list">
              {auditEvents.map((event, index) => (
                <article className="audit-entry" key={event.event_id || event.id || index}>
                  <div className="audit-entry-heading">
                    <strong>{event.action || event.event_type || 'Recorded event'}</strong>
                    <span>{event.created_at || event.timestamp || 'Time unavailable'}</span>
                  </div>
                  <div className="audit-entry-meta">
                    Actor: {readable(event.actor)} · Target: {readable(event.target_type)}
                    {' / '}{readable(event.target_id)}
                  </div>
                  <div className="audit-hash">
                    Event ID: {readable(event.event_id)}
                  </div>
                  <div className="audit-hash">
                    Event hash: {readable(event.event_hash || event.chain_hash)}
                  </div>
                  {event.details_json && (
                    <JsonRecord title="Event Details" value={event.details_json} />
                  )}
                </article>
              ))}
            </div>
          )}
        </section>}
      </div>
    );
  }

  return (
    <div className={`app-shell${compactMode ? ' compact-workspace' : ''}`}>
      <aside className="app-sidebar">
        <button className="sidebar-brand" onClick={() => setShowLanding(true)}>
          <span className="sidebar-brand-mark"><ShieldIcon /></span>
          <span>
            <strong>ASVRF</strong>
            <small>FORENSIC PLATFORM</small>
          </span>
        </button>

        <div className="sidebar-section-label">WORKSPACE</div>

        {['OPERATIONS', 'ANALYSIS', 'GOVERNANCE'].map((group) => (
          <div className="sidebar-group" key={group}>
            <div className="sidebar-group-label">{group}</div>
            {visibleModules.filter((item) => item.group === group).map((item) => (
              <button
                key={item.id}
                className={`sidebar-link${activeTab === item.id ? ' active' : ''}`}
                onClick={() => navigateTo(item.id)}
              >
                <span className="sidebar-link-number">{item.number}</span>
                <span>{item.label}</span>
              </button>
            ))}
          </div>
        ))}

        <div className="sidebar-footer">
          <span className="sidebar-footer-dot" />
          <span>ASVRF workspace</span>
          <small>Research interface</small>
        </div>
      </aside>

      <main className="app-main">
        <header className="app-topbar">
          <div>
            <div className="breadcrumb">ASVRF / WORKSPACE / {activeModule?.label}</div>
            <h1>{activeModule?.label || 'Workspace'}</h1>
            <p className="topbar-description">
              {moduleDescriptions[activeTab]}
            </p>
          </div>

          <div className="topbar-actions">
            <span className="workspace-indicator">
              {authUser.username} · {authUser.role}
            </span>
            <span className="workspace-indicator">
              <span className="status-dot" />
              WORKSPACE
            </span>
            <button
              type="button"
              className="button button-secondary theme-toggle workflow-action-button workspace-utility-button"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'dark' ? 'bright' : 'night'} mode`}
              title={`Switch to ${theme === 'dark' ? 'bright' : 'night'} mode`}
            >
              <span className={`theme-toggle-glyph ${theme === "dark" ? "glyph-sun" : "glyph-moon"}`} aria-hidden="true" />
              {theme === 'dark' ? 'Bright mode' : 'Night mode'}
            </button>
            <button className="button button-secondary workflow-action-button workspace-utility-button" onClick={() => setShowLanding(true)}>
              Platform home
            </button>
            <button className="button button-secondary workflow-action-button workspace-utility-button" onClick={signOut}>
              Sign out
            </button>
          </div>
        </header>

        <div className="module-content">
          {renderModule()}
        </div>

        <footer className="app-footer">
          <span>ASVRF · Adaptive Storage Verification &amp; Recovery Framework</span>
          <span>Evidence-led research workspace</span>
        </footer>
      </main>
    </div>
  );

  function JsonRecord({ title, value }) {
    if (value === null || value === undefined || value === '') return null;

    return (
      <details className="json-record">
        <summary>{title}</summary>
        <pre>{readable(value)}</pre>
      </details>
    );
  }
}

export default App;



