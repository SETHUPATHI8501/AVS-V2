import api from '../api';

export async function predictFingerprint(deviceId) {
  const response = await api.post('/fingerprinting/predict', { device_id: deviceId });
  return response.data;
}

function sortKeys(value) {
  if (Array.isArray(value)) return value.map(sortKeys);
  if (!value || typeof value !== 'object') return value;
  return Object.keys(value).sort().reduce((sorted, key) => {
    sorted[key] = sortKeys(value[key]);
    return sorted;
  }, {});
}

async function createLocalMetadataProfile(device) {
  if (!device || !['windows_powershell', 'lsblk', 'client_local_agent'].includes(device.discovery_source)) {
    throw new Error('A live scanned device is required to create a local metadata profile.');
  }
  if (!device.scanned_at) {
    throw new Error('The live device has no scan timestamp. Refresh the scan before retrying.');
  }
  if (!window.crypto?.subtle || typeof TextEncoder === 'undefined') {
    throw new Error('Browser SHA-256 support is unavailable.');
  }

  const attributes = {
    device_id: device.device_id,
    device_node: device.name,
    model: device.model ?? null,
    manufacturer: device.manufacturer ?? null,
    device_type: device.device_type ?? null,
    capacity: device.capacity ?? null,
    interface: device.interface ?? null,
    filesystem: device.filesystem ?? null,
    mount_point: device.mount_point ?? null,
    read_only: device.read_only ?? null,
    health_info: device.health_info ?? null,
    serial_number: device.serial_number ?? null,
    discovery_source: device.discovery_source,
    captured_at: device.scanned_at,
  };
  const canonicalRecord = JSON.stringify(sortKeys({
    profile_type: 'live_device_metadata',
    attributes,
  }));
  const digest = await window.crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(canonicalRecord)
  );
  const metadataSha256 = Array.from(new Uint8Array(digest))
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('');

  return {
    profile_type: 'live_device_metadata',
    device_id: device.device_id,
    metadata_sha256: metadataSha256,
    hash_scope: 'normalized_inventory_metadata',
    captured_at: device.scanned_at,
    generated_at: new Date().toISOString(),
    profile_origin: 'browser',
    attributes,
    limitations: [
      `This digest was generated locally in the browser from ${device.discovery_source === 'client_local_agent' ? 'client-reported' : 'live-scanned'} inventory; it is not server-signed.`,
      'The digest covers normalized inventory metadata only; it is not a hash of storage-media contents.',
      'Operating-system metadata can be incomplete or altered and does not prove device authenticity.',
      `Values reflect the last ${device.discovery_source === 'client_local_agent' ? 'client-local registration' : 'live scan'} at ${device.scanned_at}.`,
    ],
  };
}

export async function createMetadataProfile(deviceId, liveDevice) {
  if (liveDevice?.device_id !== deviceId) {
    throw new Error('The selected device does not match the live inventory record.');
  }
  return createLocalMetadataProfile(liveDevice);
}

export async function getDeviceFingerprints(deviceId) {
  const response = await api.get(`/fingerprinting/${deviceId}`);
  return response.data;
}

export async function getFingerprintHistory() {
  const response = await api.get('/fingerprinting/history');
  return response.data;
}

const fingerprintService = {
  predictFingerprint,
  createMetadataProfile,
  getDeviceFingerprints,
  getFingerprintHistory,
};

export default fingerprintService;
