import React, { useEffect, useRef, useState } from 'react';
import { hashSelectedFiles } from '../services/fileHashService.mjs';

const panelStyle = {
  background: 'var(--asvrf-panel)',
  border: '1px solid var(--asvrf-line)',
  borderRadius: 16,
  padding: 20,
  display: 'grid',
  gap: 14,
};
const VISIBLE_RESULT_LIMIT = 50;

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
  const unitIndex = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / (1024 ** unitIndex)).toFixed(unitIndex ? 2 : 0)} ${units[unitIndex]}`;
}

function csvCell(value) {
  return `"${String(value ?? '').replace(/"/g, '""')}"`;
}

export default function FileContentHashScan() {
  const inputRef = useRef(null);
  const controllerRef = useRef(null);
  const [isScanning, setIsScanning] = useState(false);
  const [progress, setProgress] = useState(null);
  const [results, setResults] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    inputRef.current?.setAttribute('webkitdirectory', '');
    inputRef.current?.setAttribute('directory', '');
  }, []);

  const handleSelection = async (event) => {
    const files = Array.from(event.currentTarget.files || []);
    event.currentTarget.value = '';
    if (!files.length) return;

    const controller = new AbortController();
    controllerRef.current = controller;
    setError('');
    setResults([]);
    setProgress({
      processedFiles: 0,
      totalFiles: files.length,
      processedBytes: 0,
      totalBytes: files.reduce((total, file) => total + file.size, 0),
      currentFile: '',
    });
    setIsScanning(true);

    try {
      const hashes = await hashSelectedFiles(files, setProgress, controller.signal);
      setResults(hashes);
    } catch (scanError) {
      if (scanError?.name === 'AbortError') {
        setError('Hash scan canceled. No files were uploaded.');
      } else {
        setError(scanError instanceof Error ? scanError.message : 'Unable to hash the selected files.');
      }
    } finally {
      controllerRef.current = null;
      setIsScanning(false);
    }
  };

  const downloadManifest = () => {
    const rows = [
      ['relative_path', 'size_bytes', 'last_modified', 'sha256'],
      ...results.map((result) => [
        result.path,
        result.size,
        result.lastModified ? new Date(result.lastModified).toISOString() : '',
        result.sha256,
      ]),
    ];
    const csv = rows.map((row) => row.map(csvCell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'asvrf-sha256-manifest.csv';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  const cancelScan = () => controllerRef.current?.abort();
  const completionPercent = progress
    ? progress.totalBytes
      ? Math.min(100, Math.round((progress.processedBytes / progress.totalBytes) * 100))
      : progress.totalFiles
        ? Math.round((progress.processedFiles / progress.totalFiles) * 100)
        : 0
    : 0;
  const visibleResults = results.slice(0, VISIBLE_RESULT_LIMIT);

  return (
    <section aria-label="Local USB file hashing" style={panelStyle}>
      <div>
        <p style={{ letterSpacing: '0.12em', textTransform: 'uppercase', color: '#38bdf8', margin: 0, fontSize: '0.75rem', fontWeight: 700 }}>
          Local browser scan
        </p>
        <h3 style={{ color: 'var(--asvrf-ink)', margin: '5px 0 8px' }}>Hash files from a USB folder</h3>
        <p style={{ color: 'var(--asvrf-muted)', fontSize: '0.9rem', lineHeight: 1.5, margin: 0 }}>
          Choose a folder on the attached drive. SHA-256 is computed in this browser in streamed chunks. Nothing—including file names, hashes, or contents—is sent to the hosted API. This does not automatically detect USB insertion or read device model/capacity.
        </p>
      </div>

      <input
        ref={inputRef}
        type="file"
        multiple
        onChange={handleSelection}
        aria-label="Choose a folder on a USB drive"
        style={{ display: 'none' }}
      />

      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={isScanning}
          style={{
            border: 'none',
            borderRadius: 999,
            padding: '11px 18px',
            background: isScanning ? '#334155' : 'linear-gradient(135deg, #38bdf8 0%, #0284c7 100%)',
            color: '#020617',
            fontWeight: 700,
            cursor: isScanning ? 'wait' : 'pointer',
          }}
        >
          {isScanning ? 'Hashing selected files…' : 'Choose USB folder and hash'}
        </button>
        {isScanning && (
          <button
            type="button"
            onClick={cancelScan}
            style={{
              borderRadius: 999,
              padding: '10px 16px',
              border: '1px solid var(--asvrf-line)',
              background: 'transparent',
              color: 'var(--asvrf-ink)',
              cursor: 'pointer',
            }}
          >
            Cancel
          </button>
        )}
        {results.length > 0 && (
          <button
            type="button"
            onClick={downloadManifest}
            style={{
              borderRadius: 999,
              padding: '10px 16px',
              border: '1px solid var(--asvrf-line)',
              background: 'transparent',
              color: 'var(--asvrf-ink)',
              cursor: 'pointer',
            }}
          >
            Download local hash manifest
          </button>
        )}
      </div>

      {progress && (
        <div aria-live="polite" style={{ color: 'var(--asvrf-muted)', fontSize: '0.85rem' }}>
          {isScanning ? (
            <>
              Hashing {progress.processedFiles} of {progress.totalFiles} files · {formatBytes(progress.processedBytes)} of {formatBytes(progress.totalBytes)} ({completionPercent}%)
              {progress.currentFile ? ` · ${progress.currentFile}` : ''}
              <progress value={completionPercent} max="100" style={{ display: 'block', width: '100%', marginTop: 8 }} />
            </>
          ) : results.length > 0 ? (
            `${results.length} file(s) hashed · ${formatBytes(results.reduce((total, item) => total + item.size, 0))} processed · results remain in this browser session.`
          ) : null}
        </div>
      )}

      {error && (
        <div role="alert" style={{ color: '#fca5a5', background: 'rgba(239, 68, 68, 0.12)', border: '1px solid rgba(239, 68, 68, 0.4)', padding: 12, borderRadius: 10 }}>
          {error}
        </div>
      )}

      {results.length > 0 && (
        <div style={{ overflowX: 'auto', maxHeight: 320, border: '1px solid var(--asvrf-line)', borderRadius: 10 }}>
          {results.length > VISIBLE_RESULT_LIMIT && (
            <p style={{ color: 'var(--asvrf-muted)', fontSize: '0.8rem', margin: 10 }}>
              Showing the first {VISIBLE_RESULT_LIMIT} of {results.length} results. Download the local manifest for all file hashes.
            </p>
          )}
          <table style={{ width: '100%', borderCollapse: 'collapse', color: 'var(--asvrf-ink)', fontSize: '0.82rem' }}>
            <thead>
              <tr style={{ textAlign: 'left', background: 'var(--asvrf-surface)', position: 'sticky', top: 0 }}>
                <th style={{ padding: 10 }}>Selected file path (local only)</th>
                <th style={{ padding: 10 }}>Size</th>
                <th style={{ padding: 10 }}>SHA-256 (local only)</th>
              </tr>
            </thead>
            <tbody>
              {visibleResults.map((result, index) => (
                <tr key={`${result.path}-${index}`} style={{ borderTop: '1px solid var(--asvrf-line)' }}>
                  <td style={{ padding: 10, overflowWrap: 'anywhere' }}>{result.path}</td>
                  <td style={{ padding: 10, whiteSpace: 'nowrap' }}>{formatBytes(result.size)}</td>
                  <td style={{ padding: 10, fontFamily: 'monospace', overflowWrap: 'anywhere' }}>{result.sha256}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
