import React, { useEffect, useRef, useState } from 'react';
import deviceService from '../services/deviceService';

const LOCAL_SCANNER_ORIGIN = 'http://127.0.0.1:8765';
const POLL_INTERVAL_MS = 5000;
const VISIBLE_RESULT_LIMIT = 50;

const panelStyle = {
  background: 'var(--asvrf-panel)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: 16,
  padding: 20,
  display: 'grid',
  gap: 14,
};

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
  const unitIndex = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / (1024 ** unitIndex)).toFixed(unitIndex ? 2 : 0)} ${units[unitIndex]}`;
}

function csvCell(value) {
  return `"${String(value ?? '').replace(/"/g, '""')}"`;
}

async function fetchUsbDevices(token) {
  const response = await fetch(createLocalRequest('/v1/devices', token));
  if (!response.ok) throw await responseError(response);
  const payload = await response.json();
  return Array.isArray(payload.devices) ? payload.devices : [];
}

function createLocalRequest(path, token, options = {}) {
  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: options.accept || 'application/json',
    ...(options.headers || {}),
  };
  return new Request(`${LOCAL_SCANNER_ORIGIN}${path}`, {
    method: options.method || 'GET',
    mode: 'cors',
    headers,
    signal: options.signal,
    targetAddressSpace: 'loopback',
  });
}

async function responseError(response) {
  const body = await response.json();
  return new Error(body.detail || `The local scanner returned HTTP ${response.status}.`);
}

export default function LocalUsbScanner({ onRegistered }) {
  const [pairingToken, setPairingToken] = useState('');
  const [pairedToken, setPairedToken] = useState('');
  const [connected, setConnected] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [autoScanEnabled, setAutoScanEnabled] = useState(false);
  const [automaticScan, setAutomaticScan] = useState(false);
  const [autoScanQueue, setAutoScanQueue] = useState([]);
  const [devices, setDevices] = useState([]);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [permissionState, setPermissionState] = useState('prompt');
  const [activeScanDevice, setActiveScanDevice] = useState(null);
  const [scanProgress, setScanProgress] = useState(null);
  const [scanSummary, setScanSummary] = useState(null);
  const [scanWarningCount, setScanWarningCount] = useState(0);
  const [scanResults, setScanResults] = useState([]);
  const [scanResultCount, setScanResultCount] = useState(0);
  const [scanError, setScanError] = useState('');
  const [registeredDevices, setRegisteredDevices] = useState({});
  const [registeringDeviceId, setRegisteringDeviceId] = useState('');
  const [registrationError, setRegistrationError] = useState('');
  const [registrationNotice, setRegistrationNotice] = useState('');
  const scanControllerRef = useRef(null);
  const scanResultsRef = useRef([]);
  const autoScanSummariesRef = useRef([]);
  const autoScanWarningCountRef = useRef(0);
  const pollInFlightRef = useRef(false);
  const autoScanAttemptedRef = useRef(new Set());
  const autoScanRunningRef = useRef(false);
  const hashScanHandlerRef = useRef(null);

  useEffect(() => {
    if (!navigator.permissions?.query) return undefined;

    let active = true;
    let permissionStatus;
    const updatePermission = () => {
      if (active && permissionStatus) setPermissionState(permissionStatus.state);
    };

    navigator.permissions.query({ name: 'loopback-network' })
      .then((result) => {
        permissionStatus = result;
        updatePermission();
        permissionStatus.addEventListener('change', updatePermission);
      })
      .catch(() => {
        if (active) setPermissionState('prompt');
      });

    return () => {
      active = false;
      permissionStatus?.removeEventListener('change', updatePermission);
    };
  }, []);

  useEffect(() => {
    if (!connected || !pairedToken) return undefined;

    let active = true;
    const poll = async () => {
      if (pollInFlightRef.current || document.visibilityState === 'hidden') return;
      pollInFlightRef.current = true;
      try {
        const latestDevices = await fetchUsbDevices(pairedToken);
        if (active) {
          setDevices(latestDevices);
          setError('');
        }
      } catch (pollError) {
        if (active) {
          setConnected(false);
          setDevices([]);
          setError(`Local scanner connection lost: ${pollError.message}`);
        }
      } finally {
        pollInFlightRef.current = false;
      }
    };

    const intervalId = window.setInterval(poll, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [connected, pairedToken]);

  const connect = async (token) => {
    const response = await fetch(createLocalRequest('/v1/health', token));
    if (!response.ok) throw await responseError(response);
    const health = await response.json();
    if (health.status !== 'ok') throw new Error('The local scanner did not report a healthy status.');

    const detectedDevices = await fetchUsbDevices(token);
    setDevices(detectedDevices);
    setPairedToken(token);
    setPairingToken('');
    setConnected(true);
    setError('');
  };

  const handleConnect = async (event) => {
    event.preventDefault();
    const token = pairingToken.trim();
    if (!token || connecting || permissionState === 'denied') return;

    setConnecting(true);
    setError('');
    try {
      await connect(token);
    } catch (connectError) {
      setError(`Could not connect to the local scanner: ${connectError.message}. Confirm it is running and allow loopback access for this site in your browser.`);
    } finally {
      setConnecting(false);
    }
  };

  const handleReconnect = async () => {
    if (!pairedToken || connecting) return;
    setConnecting(true);
    setError('');
    try {
      await connect(pairedToken);
    } catch (connectError) {
      setError(`Could not reconnect to the local scanner: ${connectError.message}`);
    } finally {
      setConnecting(false);
    }
  };

  const disconnect = () => {
    scanControllerRef.current?.abort();
    setConnected(false);
    setPairedToken('');
    setPairingToken('');
    setDevices([]);
    setScanProgress(null);
    setScanSummary(null);
    setScanResults([]);
    setScanResultCount(0);
    scanResultsRef.current = [];
    setAutoScanQueue([]);
    autoScanAttemptedRef.current.clear();
    setError('');
    setScanError('');
  };

  const refreshDevices = async () => {
    if (!pairedToken || refreshing) return;
    setRefreshing(true);
    setError('');
    try {
      setDevices(await fetchUsbDevices(pairedToken));
      setConnected(true);
    } catch (refreshError) {
      setConnected(false);
      setDevices([]);
      setError(`Could not refresh local USB devices: ${refreshError.message}`);
    } finally {
      setRefreshing(false);
    }
  };

  const registerDevice = async (device) => {
    if (registeringDeviceId) return;
    setRegisteringDeviceId(device.device_id);
    setRegistrationError('');
    setRegistrationNotice('');
    try {
      const storageKey = 'asvrf.localScanner.clientInstanceId';
      let clientInstanceId = window.localStorage.getItem(storageKey);
      if (!clientInstanceId) {
        clientInstanceId = window.crypto.randomUUID();
        window.localStorage.setItem(storageKey, clientInstanceId);
      }

      const registered = await deviceService.registerLocalDevice({
        client_instance_id: clientInstanceId,
        local_device_id: device.device_id,
        model: device.model || 'Unknown',
        manufacturer: device.manufacturer || 'Unknown',
        device_type: device.device_type || 'unknown',
        capacity: device.capacity || 'Unknown',
        interface: device.interface || 'USB',
        filesystem: device.filesystem || 'unknown',
        read_only: Boolean(device.read_only),
      });
      setRegisteredDevices((current) => ({
        ...current,
        [device.device_id]: registered.device_id,
      }));
      setRegistrationNotice(
        `${device.model || device.name} is available in Case Workflow and Forensic Fingerprinting as ${registered.device_id}. Only device metadata was shared; no serial number, local mount path, file names, contents, or hashes were sent.`,
      );
      if (onRegistered) await onRegistered();
    } catch (registerError) {
      setRegistrationError(
        registerError?.response?.data?.detail
          || registerError?.message
          || 'Could not register this USB device for other product phases.',
      );
    } finally {
      setRegisteringDeviceId('');
    }
  };

  const handleHashScan = async (device, isAutomatic = false) => {
    if (!pairedToken || activeScanDevice) return;

    const controller = new AbortController();
    scanControllerRef.current = controller;
    if (!isAutomatic) {
      scanResultsRef.current = [];
      autoScanSummariesRef.current = [];
      autoScanWarningCountRef.current = 0;
      setScanResults([]);
      setScanResultCount(0);
      setScanSummary(null);
      setScanWarningCount(0);
    }
    setActiveScanDevice(device);
    setAutomaticScan(isAutomatic);
    setScanProgress({ files_hashed: 0, bytes_hashed: 0, current_file: '' });
    setScanError('');

    let reader;
    try {
      const response = await fetch(createLocalRequest(
        `/v1/devices/${encodeURIComponent(device.device_id)}/hash`,
        pairedToken,
        { method: 'POST', accept: 'application/x-ndjson', signal: controller.signal },
      ));
      if (!response.ok) throw await responseError(response);
      if (!response.body) throw new Error('The browser cannot read the local scanner response stream.');

      reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let completed = false;
      let warningCount = isAutomatic ? autoScanWarningCountRef.current : 0;

      const handleEvent = (line) => {
        if (!line.trim()) return;
        const message = JSON.parse(line);
        if (message.type === 'file') {
          scanResultsRef.current.push({
            ...message,
            device_label: isAutomatic ? device.model || device.name : '',
          });
          const resultCount = scanResultsRef.current.length;
          if (resultCount % 25 === 0) {
            setScanResultCount(resultCount);
            setScanResults(scanResultsRef.current.slice(0, VISIBLE_RESULT_LIMIT));
            setScanProgress({
              files_hashed: message.files_hashed,
              bytes_hashed: message.bytes_hashed,
              current_file: '',
            });
          }
        } else if (message.type === 'progress') {
          setScanProgress({
            files_hashed: message.files_hashed,
            bytes_hashed: message.bytes_hashed,
            current_file: message.current_file || '',
          });
        } else if (message.type === 'warning') {
          warningCount += 1;
          if (isAutomatic) autoScanWarningCountRef.current = warningCount;
          setScanWarningCount(warningCount);
        } else if (message.type === 'complete') {
          completed = true;
          let summary = message.summary;
          if (isAutomatic) {
            autoScanSummariesRef.current.push(message.summary);
            summary = autoScanSummariesRef.current.reduce(
              (total, item) => ({
                files_hashed: total.files_hashed + item.files_hashed,
                bytes_hashed: total.bytes_hashed + item.bytes_hashed,
                skipped_entries: total.skipped_entries + item.skipped_entries,
                cancelled: total.cancelled || item.cancelled,
              }),
              { files_hashed: 0, bytes_hashed: 0, skipped_entries: 0, cancelled: false },
            );
          }
          setScanSummary(summary);
          setScanResultCount(scanResultsRef.current.length);
          setScanResults(scanResultsRef.current.slice(0, VISIBLE_RESULT_LIMIT));
          setScanProgress({
            files_hashed: message.summary.files_hashed,
            bytes_hashed: message.summary.bytes_hashed,
            current_file: '',
          });
        } else if (message.type === 'error') {
          throw new Error(message.message || 'The local scanner could not finish hashing.');
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
        let newlineIndex = buffer.indexOf('\n');
        while (newlineIndex !== -1) {
          handleEvent(buffer.slice(0, newlineIndex));
          buffer = buffer.slice(newlineIndex + 1);
          newlineIndex = buffer.indexOf('\n');
        }
        if (done) break;
      }
      if (buffer.trim()) handleEvent(buffer);
      if (!completed) throw new Error('The local scanner ended the stream before reporting completion.');
    } catch (hashError) {
      setScanResultCount(scanResultsRef.current.length);
      setScanResults(scanResultsRef.current.slice(0, VISIBLE_RESULT_LIMIT));
      if (hashError?.name === 'AbortError') {
        setScanError('Scan canceled. No files or hashes were sent to the hosted application.');
      } else {
        setScanError(hashError instanceof Error ? hashError.message : 'The local USB scan failed.');
      }
    } finally {
      reader?.releaseLock();
      scanControllerRef.current = null;
      setActiveScanDevice(null);
      setAutomaticScan(false);
      if (isAutomatic) autoScanRunningRef.current = false;
    }
  };

  hashScanHandlerRef.current = handleHashScan;

  useEffect(() => {
    if (!connected || !autoScanEnabled) {
      if (!connected) autoScanAttemptedRef.current.clear();
      setAutoScanQueue([]);
      return;
    }

    const mountedIds = new Set(
      devices.filter((device) => device.mount_points?.length).map((device) => device.device_id),
    );
    for (const attemptedId of autoScanAttemptedRef.current) {
      if (!mountedIds.has(attemptedId)) autoScanAttemptedRef.current.delete(attemptedId);
    }

    setAutoScanQueue((current) => {
      const currentQueue = current.filter((deviceId) => mountedIds.has(deviceId));
      const queuedIds = new Set(currentQueue);
      const newlyDetectedIds = devices
        .filter((device) => device.mount_points?.length)
        .map((device) => device.device_id)
        .filter((deviceId) => !autoScanAttemptedRef.current.has(deviceId) && !queuedIds.has(deviceId));

      newlyDetectedIds.forEach((deviceId) => autoScanAttemptedRef.current.add(deviceId));
      return [...currentQueue, ...newlyDetectedIds];
    });
  }, [autoScanEnabled, connected, devices]);

  useEffect(() => {
    if (!autoScanEnabled || !connected || !pairedToken || activeScanDevice || autoScanRunningRef.current) return;
    if (!autoScanQueue.length) return;

    const [nextDeviceId, ...remainingQueue] = autoScanQueue;
    const device = devices.find((item) => item.device_id === nextDeviceId);
    setAutoScanQueue(remainingQueue);
    if (!device) return;

    autoScanRunningRef.current = true;
    hashScanHandlerRef.current?.(device, true);
  }, [activeScanDevice, autoScanEnabled, autoScanQueue, connected, devices, pairedToken]);

  const handleAutoScanToggle = (event) => {
    const enabled = event.target.checked;
    setAutoScanEnabled(enabled);
    if (enabled) {
      scanResultsRef.current = [];
      autoScanSummariesRef.current = [];
      autoScanWarningCountRef.current = 0;
      setScanResults([]);
      setScanResultCount(0);
      setScanSummary(null);
      setScanWarningCount(0);
      setScanError('');
    }
    if (!enabled) {
      setAutoScanQueue([]);
      autoScanAttemptedRef.current.clear();
      if (automaticScan && activeScanDevice) {
        autoScanAttemptedRef.current.add(activeScanDevice.device_id);
      }
    }
  };

  const cancelHashScan = () => {
    if (automaticScan) setAutoScanQueue([]);
    scanControllerRef.current?.abort();
  };

  const downloadManifest = () => {
    const rows = [
      ['device', 'relative_path', 'size_bytes', 'last_modified', 'sha256'],
      ...scanResultsRef.current.map((result) => [
        result.device_label,
        result.path,
        result.size_bytes,
        result.last_modified ? new Date(result.last_modified * 1000).toISOString() : '',
        result.sha256,
      ]),
    ];
    const csv = rows.map((row) => row.map(csvCell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'asvrf-usb-sha256-manifest.csv';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  return (
    <section aria-label="Local USB scanner" style={panelStyle}>
      <div>
        <p style={{ letterSpacing: '0.12em', textTransform: 'uppercase', color: '#38bdf8', margin: 0, fontSize: '0.75rem', fontWeight: 700 }}>
          Client-side hardware scanner
        </p>
        <h3 style={{ color: 'var(--asvrf-ink)', margin: '5px 0 8px' }}>Detect and scan a connected USB drive</h3>
        <p style={{ color: 'var(--asvrf-muted)', fontSize: '0.9rem', lineHeight: 1.5, margin: 0 }}>
          Install and run the local scanner on this PC, then connect it here. USB detection refreshes every 5 seconds. Register a device to make its limited inventory metadata available to Case Workflow and Forensic Fingerprinting. Scanning always opens files read-only; the drive&apos;s write-protection status does not change this.
        </p>
      </div>

      {!connected && pairedToken ? (
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ color: 'var(--asvrf-muted)' }}>Local scanner disconnected.</span>
          <button type="button" onClick={handleReconnect} disabled={connecting} style={smallButtonStyle}>
            {connecting ? 'Connecting…' : 'Reconnect'}
          </button>
          <button type="button" onClick={disconnect} style={smallButtonStyle}>Clear pairing</button>
        </div>
      ) : !connected ? (
        <form onSubmit={handleConnect} style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <input
            type="password"
            autoComplete="off"
            aria-label="Local scanner pairing token"
            placeholder="Paste pairing token from the local scanner window"
            value={pairingToken}
            onChange={(event) => setPairingToken(event.target.value)}
            style={{
              flex: 1,
              minWidth: 260,
              padding: '11px 14px',
              borderRadius: 10,
              border: '1px solid var(--asvrf-line)',
              background: 'var(--asvrf-input)',
              color: 'var(--asvrf-ink)',
            }}
          />
          <button
            type="submit"
            disabled={!pairingToken.trim() || connecting || permissionState === 'denied'}
            style={{
              border: 'none',
              borderRadius: 999,
              padding: '11px 18px',
              background: '#0284c7',
              color: '#fff',
              fontWeight: 700,
              cursor: connecting ? 'wait' : 'pointer',
              opacity: !pairingToken.trim() || permissionState === 'denied' ? 0.6 : 1,
            }}
          >
            {connecting ? 'Connecting…' : 'Connect local scanner'}
          </button>
        </form>
      ) : (
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <span role="status" style={{ color: '#34d399', fontWeight: 700 }}>Local scanner connected</span>
          <span style={{ color: 'var(--asvrf-muted)', fontSize: '0.82rem' }}>USB devices refresh every 5 seconds.</span>
          <button type="button" onClick={refreshDevices} disabled={refreshing} style={smallButtonStyle}>
            {refreshing ? 'Refreshing…' : 'Refresh now'}
          </button>
          <button type="button" onClick={disconnect} style={smallButtonStyle}>Disconnect</button>
        </div>
      )}

      {permissionState === 'denied' && !connected && (
        <div role="alert" style={noticeStyle}>
          Loopback access is blocked. In Chrome or Edge, open this site&apos;s permissions and allow Local network/Loopback access, then reconnect.
        </div>
      )}

      <label style={{ display: 'flex', alignItems: 'flex-start', gap: 9, color: 'var(--asvrf-ink)', fontSize: '0.88rem' }}>
        <input
          type="checkbox"
          checked={autoScanEnabled}
          disabled={Boolean(activeScanDevice && !automaticScan)}
          onChange={handleAutoScanToggle}
          style={{ marginTop: 3, accentColor: '#0284c7' }}
        />
        <span>
          <strong>Automatically scan newly detected USB drives (opt-in)</strong>
          <span style={{ display: 'block', color: 'var(--asvrf-muted)', marginTop: 3 }}>
            Off by default. When enabled on this page, hashes every file on mounted USB drives, including drives already connected. Large drives may take a long time. Reads are local and read-only; you can cancel.
          </span>
        </span>
      </label>

      {error && <div role="alert" style={errorStyle}>{error}</div>}
      {registrationError && <div role="alert" style={errorStyle}>{registrationError}</div>}
      {registrationNotice && <div role="status" style={noticeStyle}>{registrationNotice}</div>}

      {connected && (
        <div style={{ display: 'grid', gap: 10 }}>
          {devices.length === 0 ? (
            <p style={{ color: 'var(--asvrf-muted)', margin: 0 }}>No USB storage devices detected. Connect a USB drive; this list refreshes automatically.</p>
          ) : devices.map((device) => {
            const isHashing = activeScanDevice?.device_id === device.device_id;
            return (
              <article
                key={device.device_id}
                style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto', gap: 12, alignItems: 'center', padding: 14, border: '1px solid var(--asvrf-line)', borderRadius: 12 }}
              >
                <div style={{ minWidth: 0 }}>
                  <strong style={{ color: 'var(--asvrf-ink)' }}>{device.model || device.name}</strong>
                  <div style={{ color: 'var(--asvrf-muted)', fontSize: '0.82rem', marginTop: 4 }}>
                    {device.name} · {device.capacity} · {device.filesystem}
                  </div>
                  <div style={{ color: 'var(--asvrf-muted)', fontSize: '0.82rem', marginTop: 3 }}>
                    Mounted at: {device.mount_points?.length ? device.mount_points.join(', ') : 'Not mounted'}
                  </div>
                  <div style={{ color: 'var(--asvrf-muted)', fontSize: '0.82rem', marginTop: 3 }}>
                    Drive write-protected (OS-reported): {device.read_only ? 'Yes' : 'No'} · Scanner writes: Never
                  </div>
                </div>
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    onClick={() => registerDevice(device)}
                    disabled={Boolean(registeringDeviceId)}
                    style={{ ...smallButtonStyle, opacity: registeringDeviceId ? 0.6 : 1 }}
                  >
                    {registeringDeviceId === device.device_id
                      ? 'Registering…'
                      : registeredDevices[device.device_id]
                        ? 'Update workflow record'
                        : 'Register for other phases'}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleHashScan(device)}
                    disabled={!device.mount_points?.length || Boolean(activeScanDevice)}
                    style={{ ...smallButtonStyle, opacity: !device.mount_points?.length || activeScanDevice ? 0.6 : 1 }}
                  >
                    {isHashing ? 'Scanning files…' : 'Scan USB files'}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {activeScanDevice && (
        <div aria-live="polite" style={{ color: 'var(--asvrf-muted)', fontSize: '0.85rem' }}>
          {automaticScan ? 'Automatically scanning' : 'Scanning'} {activeScanDevice.model || activeScanDevice.name}: {scanProgress?.files_hashed || 0} files · {formatBytes(scanProgress?.bytes_hashed || 0)} read
          {scanProgress?.current_file ? ` · ${scanProgress.current_file}` : ''}
          <button type="button" onClick={cancelHashScan} style={{ ...smallButtonStyle, marginLeft: 10 }}>Cancel scan</button>
        </div>
      )}

      {scanError && <div role="alert" style={errorStyle}>{scanError}</div>}

      {scanSummary && !activeScanDevice && (
        <div role="status" style={noticeStyle}>
          {autoScanSummariesRef.current.length > 0
            ? `Automatic scan totals (${autoScanSummariesRef.current.length} drive(s)): `
            : 'Scan finished: '}
          {scanSummary.files_hashed} file(s), {formatBytes(scanSummary.bytes_hashed)} hashed, {scanSummary.skipped_entries} unreadable or skipped item(s).
          {scanSummary.cancelled ? ' Scan was canceled.' : ''}
          {' '}Hashes and file paths stay in this browser; nothing was uploaded.
          {scanWarningCount > 0 ? ` ${scanWarningCount} file-change warning(s) occurred.` : ''}
        </div>
      )}

      {scanResultCount > 0 && (
        <>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <span style={{ color: 'var(--asvrf-muted)', fontSize: '0.82rem' }}>
              Showing {scanResults.length} of {scanResultCount} local hash results.
            </span>
            {scanSummary && (
              <button type="button" onClick={downloadManifest} style={smallButtonStyle}>
                Download local hash manifest
              </button>
            )}
          </div>
          <div style={{ overflowX: 'auto', maxHeight: 320, border: '1px solid var(--asvrf-line)', borderRadius: 10 }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', color: 'var(--asvrf-ink)', fontSize: '0.82rem' }}>
              <thead>
                <tr style={{ textAlign: 'left', background: 'var(--asvrf-surface)', position: 'sticky', top: 0 }}>
                  <th style={{ padding: 10 }}>Drive / relative path (local only)</th>
                  <th style={{ padding: 10 }}>Size</th>
                  <th style={{ padding: 10 }}>SHA-256 (local only)</th>
                </tr>
              </thead>
              <tbody>
                {scanResults.map((result, index) => (
                  <tr key={`${result.path}-${index}`} style={{ borderTop: '1px solid var(--asvrf-line)' }}>
                    <td style={{ padding: 10, overflowWrap: 'anywhere' }}>
                      {result.device_label ? `${result.device_label}: ` : ''}{result.path}
                    </td>
                    <td style={{ padding: 10, whiteSpace: 'nowrap' }}>{formatBytes(result.size_bytes)}</td>
                    <td style={{ padding: 10, fontFamily: 'monospace', overflowWrap: 'anywhere' }}>{result.sha256}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

const smallButtonStyle = {
  borderRadius: 999,
  padding: '8px 14px',
  border: '1px solid var(--asvrf-line)',
  background: 'transparent',
  color: 'var(--asvrf-ink)',
  cursor: 'pointer',
  fontWeight: 600,
};

const noticeStyle = {
  color: '#bbf7d0',
  background: 'rgba(16, 185, 129, 0.1)',
  border: '1px solid rgba(16, 185, 129, 0.35)',
  padding: 12,
  borderRadius: 10,
  fontSize: '0.85rem',
};

const errorStyle = {
  color: '#fca5a5',
  background: 'rgba(239, 68, 68, 0.12)',
  border: '1px solid rgba(239, 68, 68, 0.4)',
  padding: 12,
  borderRadius: 10,
  fontSize: '0.85rem',
};
