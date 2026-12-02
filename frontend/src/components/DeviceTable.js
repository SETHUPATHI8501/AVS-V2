import React, { useState, useMemo } from 'react';

const tableHeaderStyle = {
  padding: '14px 16px',
  textAlign: 'left',
  fontSize: '0.75rem',
  fontWeight: 700,
  textTransform: 'uppercase',
  letterSpacing: '0.12em',
  color: 'var(--asvrf-muted)',
  borderBottom: '1px solid var(--asvrf-line)',
  cursor: 'pointer',
  userSelect: 'none',
};

const tableCellStyle = {
  padding: '16px',
  fontSize: '0.9rem',
  color: 'var(--asvrf-ink)',
  borderBottom: '1px solid var(--asvrf-line)',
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
    padding: '3px 10px',
    borderRadius: '9999px',
    fontSize: '0.75rem',
    fontWeight: 600,
    background: bg,
    color: color,
    border: `1px solid ${color}40`,
  };
};

export default function DeviceTable({ devices = [], onSelectDevice }) {
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [sortField, setSortField] = useState('name');
  const [sortDirection, setSortDirection] = useState('asc');

  const filteredAndSortedDevices = useMemo(() => {
    return devices
      .filter((device) => {
        // Type filter
        if (typeFilter !== 'ALL' && device.device_type !== typeFilter) {
          return false;
        }

        // Search query filter
        if (!search.trim()) return true;
        const q = search.toLowerCase();
        return (
          device.device_id?.toLowerCase().includes(q) ||
          device.name?.toLowerCase().includes(q) ||
          device.model?.toLowerCase().includes(q) ||
          device.manufacturer?.toLowerCase().includes(q) ||
          device.device_type?.toLowerCase().includes(q) ||
          device.filesystem?.toLowerCase().includes(q) ||
          device.mount_point?.toLowerCase().includes(q) ||
          device.interface?.toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        let valA = a[sortField] ?? '';
        let valB = b[sortField] ?? '';

        if (typeof valA === 'string') valA = valA.toLowerCase();
        if (typeof valB === 'string') valB = valB.toLowerCase();

        if (valA < valB) return sortDirection === 'asc' ? -1 : 1;
        if (valA > valB) return sortDirection === 'asc' ? 1 : -1;
        return 0;
      });
  }, [devices, search, typeFilter, sortField, sortDirection]);

  function handleSort(field) {
    if (sortField === field) {
      setSortDirection((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortField(field);
      setSortDirection('asc');
    }
  }

  function getSortIndicator(field) {
    if (sortField !== field) return ' ↕';
    return sortDirection === 'asc' ? ' ↑' : ' ↓';
  }

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      {/* Controls: Search and Filter */}
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ flex: 1, minWidth: 260 }}>
          <input
            type="text"
            placeholder="Search by device name, model, manufacturer, filesystem..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{
              width: '100%',
              padding: '12px 16px',
              borderRadius: '12px',
              border: '1px solid var(--asvrf-line)',
              background: 'var(--asvrf-input)',
              color: 'var(--asvrf-ink)',
              fontSize: '0.9rem',
              outline: 'none',
            }}
          />
        </div>

        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <span style={{ fontSize: '0.8rem', color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.1em' }}>Filter Type:</span>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            style={{
              padding: '10px 14px',
              borderRadius: '12px',
              border: '1px solid var(--asvrf-line)',
              background: 'var(--asvrf-input)',
              color: 'var(--asvrf-ink)',
              fontSize: '0.85rem',
              outline: 'none',
              cursor: 'pointer',
            }}
          >
            <option value="ALL">All Device Types</option>
            <option value="NVMe SSD">NVMe SSD</option>
            <option value="SATA SSD">SATA SSD</option>
            <option value="HDD">HDD</option>
            <option value="USB flash drive">USB flash drive</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>
      </div>

      {/* Device Table */}
      <div style={{ overflowX: 'auto', borderRadius: '16px', border: '1px solid var(--asvrf-line)', background: 'var(--asvrf-surface)' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', textWidth: 'left' }}>
          <thead>
            <tr>
              <th style={tableHeaderStyle} onClick={() => handleSort('device_id')}>ID{getSortIndicator('device_id')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('name')}>Device & Model{getSortIndicator('name')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('device_type')}>Type{getSortIndicator('device_type')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('capacity')}>Capacity{getSortIndicator('capacity')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('interface')}>Interface{getSortIndicator('interface')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('filesystem')}>Filesystem{getSortIndicator('filesystem')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('mount_point')}>Mount Point{getSortIndicator('mount_point')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('health_info')}>Health{getSortIndicator('health_info')}</th>
              <th style={tableHeaderStyle} onClick={() => handleSort('discovery_source')}>Source{getSortIndicator('discovery_source')}</th>
              <th style={{ ...tableHeaderStyle, cursor: 'default' }}>Action</th>
            </tr>
          </thead>
          <tbody>
            {filteredAndSortedDevices.length > 0 ? (
              filteredAndSortedDevices.map((device) => (
                <tr key={device.id || device.device_id} style={{ transition: 'background 0.2s' }}>
                  <td style={{ ...tableCellStyle, fontFamily: 'monospace', color: '#38bdf8' }}>
                    {device.device_id}
                  </td>
                  <td style={tableCellStyle}>
                    <div style={{ fontWeight: 600, color: 'var(--asvrf-ink)' }}>{device.model && device.model !== 'Unknown' ? device.model : device.name}</div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--asvrf-muted)' }}>{device.name} {device.manufacturer && device.manufacturer !== 'Unknown' ? `(${device.manufacturer})` : ''}</div>
                  </td>
                  <td style={tableCellStyle}>
                    <span style={badgeStyle(device.device_type)}>{device.device_type || 'Unknown'}</span>
                  </td>
                  <td style={{ ...tableCellStyle, fontWeight: 600 }}>{device.capacity || 'Unknown'}</td>
                  <td style={tableCellStyle}>{device.interface || 'Unknown'}</td>
                  <td style={tableCellStyle}>
                    <code style={{ background: 'var(--asvrf-input)', color: 'var(--asvrf-ink)', padding: '2px 6px', borderRadius: '4px', fontSize: '0.8rem' }}>
                      {device.filesystem || 'unknown'}
                    </code>
                  </td>
                  <td style={tableCellStyle}>{device.mount_point || 'Unmounted'}</td>
                  <td style={tableCellStyle}>
                    <span style={{ color: /PASSED|GOOD|Health:\s*Healthy/i.test(device.health_info || '') ? '#16866f' : 'var(--asvrf-muted)', fontSize: '0.85rem' }}>
                      {device.health_info || 'Unknown'}
                    </span>
                  </td>
                  <td style={tableCellStyle}>
                    {device.discovery_source === 'windows_powershell'
                      ? 'Live · Windows'
                      : device.discovery_source === 'lsblk'
                        ? 'Live · Linux'
                        : device.discovery_source === 'mock'
                          ? 'Mock'
                          : device.discovery_source || 'Unknown'}
                  </td>
                  <td style={tableCellStyle}>
                    <button
                      onClick={() => onSelectDevice(device)}
                      style={{
                        padding: '6px 14px',
                        borderRadius: '9999px',
                        border: '1px solid rgba(56, 189, 248, 0.4)',
                        background: 'rgba(56, 189, 248, 0.1)',
                        color: '#38bdf8',
                        fontWeight: 600,
                        fontSize: '0.8rem',
                        cursor: 'pointer',
                      }}
                    >
                      View Details
                    </button>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={10} style={{ ...tableCellStyle, textAlign: 'center', padding: '40px 16px', color: 'var(--asvrf-muted)' }}>
                  {devices.length === 0
                    ? 'No storage devices scanned yet. Click "Scan Connected Devices" to begin detection.'
                    : 'No devices match your search filter criteria.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
