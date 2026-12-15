const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(message, status, payload = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

async function request(path, options = {}) {
  const url = `${API_BASE_URL}${path}`;
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };

  let response;
  try {
    response = await fetch(url, {
      ...options,
      headers,
    });
  } catch (err) {
    throw new ApiError(
      `Cannot reach BridgeOps API at ${API_BASE_URL}. Ensure FastAPI is running. (${err.message})`,
      0
    );
  }

  if (response.status === 204) {
    return null;
  }

  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }

  if (!response.ok) {
    const detail =
      (Array.isArray(data?.detail)
        ? data.detail.map((item) => item.msg || JSON.stringify(item)).join('; ')
        : data?.detail) || `Request failed with HTTP ${response.status}`;
    throw new ApiError(detail, response.status, data);
  }

  return data;
}

export function isSafeHttpUrl(value) {
  if (!value || typeof value !== 'string') return false;
  try {
    const parsed = new URL(value);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

export const apiClient = {
  getHealth: () => request('/api/health'),
  getConfig: () => request('/api/config'),
  getTargets: () => request('/api/targets'),
  getCatalog: () => request('/api/catalog'),

  listDeployments: (limit = 50, offset = 0) =>
    request(`/api/deployments?limit=${encodeURIComponent(limit)}&offset=${encodeURIComponent(offset)}`),
  createDeployment: (payload) =>
    request('/api/deployments', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getDeployment: (deploymentId) => request(`/api/deployments/${encodeURIComponent(deploymentId)}`),
  triggerDeployment: (deploymentId, { retry = false } = {}) =>
    request(`/api/deployments/${encodeURIComponent(deploymentId)}/trigger`, {
      method: 'POST',
      body: JSON.stringify({ retry }),
    }),

  listSecurityRules: () => request('/api/security/rules'),
  createSecurityRule: (payload) =>
    request('/api/security/rules', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSecurityRule: (ruleId, payload) =>
    request(`/api/security/rules/${encodeURIComponent(ruleId)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteSecurityRule: (ruleId) =>
    request(`/api/security/rules/${encodeURIComponent(ruleId)}`, {
      method: 'DELETE',
    }),
  applySecurityRule: (ruleId, { confirmPublicExposure = false } = {}) =>
    request(`/api/security/rules/${encodeURIComponent(ruleId)}/apply`, {
      method: 'POST',
      body: JSON.stringify({ confirm_public_exposure: confirmPublicExposure }),
    }),
  listSecurityAuditLogs: () => request('/api/security/audit'),
};
