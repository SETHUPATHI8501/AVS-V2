import api from '../api';

export async function predictFingerprint(deviceId) {
  const response = await api.post('/fingerprinting/predict', { device_id: deviceId });
  return response.data;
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
  getDeviceFingerprints,
  getFingerprintHistory,
};

export default fingerprintService;
