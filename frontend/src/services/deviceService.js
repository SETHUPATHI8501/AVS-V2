import api from '../api';

export async function fetchDevices() {
  const response = await api.get('/devices');
  return response.data;
}

export async function scanDevices(options = {}) {
  const response = await api.post('/devices/scan', options);
  return response.data;
}

export async function getDeviceDetails(deviceId) {
  const response = await api.get(`/devices/${deviceId}`);
  return response.data;
}

export async function getPhysicalSanitizationStatus() {
  const response = await api.get('/devices/physical-sanitization/status');
  return response.data;
}

const deviceService = {
  fetchDevices,
  scanDevices,
  getDeviceDetails,
  getPhysicalSanitizationStatus,
};

export default deviceService;
