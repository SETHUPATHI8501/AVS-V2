import api from '../api';

export async function listCases() {
  const res = await api.get('/cases');
  return res.data;
}

export async function createCase(payload) {
  const res = await api.post('/cases', payload);
  return res.data;
}

export async function getCaseBundle(caseId) {
  const res = await api.get(`/cases/${caseId}`);
  return res.data;
}

export async function planPolicy(payload) {
  const res = await api.post('/policy/plan', payload);
  return res.data;
}

export async function executeSanitization(payload) {
  const res = await api.post('/sanitization/execute', payload);
  return res.data;
}

export async function verifySanitization(payload) {
  const res = await api.post('/sanitization/verify', payload);
  return res.data;
}

export async function acquireForensics(payload) {
  const res = await api.post('/forensics/acquire', payload);
  return res.data;
}

export async function assessRisk(payload) {
  const res = await api.post('/risk/assess', payload);
  return res.data;
}

export async function issueCertificate(caseId, issuedBy = 'asvrf-governance') {
  const res = await api.post(`/certificates/issue/${caseId}?issued_by=${encodeURIComponent(issuedBy)}`);
  return res.data;
}

export async function getAuditEvents(caseId = null) {
  const url = caseId ? `/audit?case_id=${encodeURIComponent(caseId)}` : '/audit';
  const res = await api.get(url);
  return res.data;
}

export async function getResearchBenchmarks() {
  const res = await api.get('/research/benchmarks');
  return res.data;
}

const workflowService = {
  listCases,
  createCase,
  getCaseBundle,
  planPolicy,
  executeSanitization,
  verifySanitization,
  acquireForensics,
  assessRisk,
  issueCertificate,
  getAuditEvents,
  getResearchBenchmarks,
};

export default workflowService;
