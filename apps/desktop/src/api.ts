import type { CatalogItem, ParsedSoftware, Plan, Platform } from './types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8765';

function clientId() {
  let id = localStorage.getItem('mxim-client-id') || localStorage.getItem('zlm-client-id');
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem('mxim-client-id', id);
  }
  return id;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    });
  } catch {
    throw new Error('连不上服务端。请确认 Python 服务已在 8765 端口启动。');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `请求失败（${response.status}）`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  catalog: () => request<{ items: CatalogItem[]; slogan: string }>('/api/catalog'),
  parse: (query: string) => request<ParsedSoftware>('/api/software/parse', { method: 'POST', body: JSON.stringify({ query }) }),
  versions: (software: string, platform: Platform, source?: string) =>
    request<{ versions: string[]; stable: string; source: string }>(`/api/versions?software=${encodeURIComponent(software)}&platform=${platform}${source && ['npm', 'pypi', 'github', 'maven'].includes(source) ? `&source=${source}` : ''}`),
  generate: (payload: { query: string; software: string; version: string; platform: Platform; architecture: string; appVersion: string }) =>
    request<Plan>('/api/plans/generate', { method: 'POST', body: JSON.stringify({ ...payload, client_id: clientId(), app_version: payload.appVersion }) }),
  feedback: (planId: string, rating: 'effective' | 'ineffective', comment: string) =>
    request<{ message: string }>('/api/feedback', { method: 'POST', body: JSON.stringify({ plan_id: planId, client_id: clientId(), rating, comment }) }),
};
