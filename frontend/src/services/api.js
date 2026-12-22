import axios from 'axios';

const configured = import.meta.env.VITE_API_BASE_URL;
export const API_BASE_URL = import.meta.env.PROD
  ? /^(https:\/\/|\/(?!\/))/.test(configured || '')
    ? configured
    : '/api'
  : configured || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 210000,
  withCredentials: true,
  headers: { 'X-LexPulse': '1' },
});

api.interceptors.response.use(
  (response) => {
    if (
      ['/auth/logout', '/auth/register', '/auth/login'].includes(
        response.config.url,
      ) &&
      typeof window !== 'undefined'
    ) {
      // Notify other tabs without storing any session credentials.
      const action = response.config.url === '/auth/logout' ? 'logout' : 'login';
      try {
        window.localStorage.setItem('lex-session-change', `${action}:${Date.now()}`);
      } catch {
        // Storage restrictions must not turn a successful auth response into a failure.
      }
    }
    return response;
  },
  (error) => {
    if (
      error.response?.status === 401 &&
      !error.config?.url?.startsWith('/auth/')
    ) {
      window.dispatchEvent(new Event('lex-expired'));
    }
    return Promise.reject(error);
  },
);

export async function signOut() {
  await api.post('/auth/logout');
  window.location.replace('/');
}

export function handleSessionChange(event, expire) {
  if (event.key !== 'lex-session-change') return;
  if (event.newValue?.startsWith('logout:')) {
    window.location.replace('/');
    return;
  }
  expire();
}

export function extractErrorMessage(error) {
  if (['ECONNABORTED', 'ETIMEDOUT'].includes(error.code)) {
    return error.config?.url?.startsWith('/analysis/analyse/')
      ? 'Analysis request timed out. Check review history before retrying.'
      : 'Request timed out. Check your connection and try again.';
  }
  if (typeof error.response?.data?.detail === 'string') {
    return error.response.data.detail;
  }
  if (error.code === 'ERR_NETWORK' || !error.response) {
    return `Cannot reach backend server at ${API_BASE_URL}. Please ensure FastAPI is running.`;
  }
  return 'Request failed. Refresh and try again.';
}

export const getApiInfo = async () => {
  const { data } = await api.get('/');
  return data;
};

export const uploadContract = async (file, onUploadProgress) => {
  const formData = new FormData();
  formData.append('file', file);
  const { data } = await api.post('/contracts/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress,
  });
  return data;
};

export const getContracts = async () => {
  const { data } = await api.get('/contracts/');
  return data.contracts || [];
};

export const getContractById = async (contractId) => {
  const { data } = await api.get(`/contracts/${contractId}`);
  return data.contract;
};

export const getAnalysisProviders = async () => {
  const { data } = await api.get('/analysis/providers');
  return data;
};

export const analyzeContract = async (contractId, provider, deadline) => {
  if (!['groq', 'gemini'].includes(provider)) throw new Error('Unknown AI provider');
  const { data } = await api.post(`/analysis/analyse/${contractId}`, null, {
    timeout: (Number.isInteger(deadline) && deadline > 0 && deadline <= 215
      ? deadline + 30
      : 245) * 1000,
    params: { provider },
    headers: { 'X-AI-Consent': `confirmed:${provider}` },
  });
  return data;
};

export const getAllAnalyses = async () => {
  const { data } = await api.get('/analysis/');
  return data.analyses || [];
};

export const getAnalysisById = async (analysisId) => {
  const { data } = await api.get(`/analysis/${analysisId}`);
  return data.analysis;
};

export const getContractAnalyses = async (contractId) => {
  const { data } = await api.get(`/analysis/contract/${contractId}`);
  return data;
};

export default api;
