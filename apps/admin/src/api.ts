import type { Client, Feedback, Plan, Summary } from './types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8765';
const DEFAULT_KEY = import.meta.env.VITE_ADMIN_API_KEY || 'mengxin-install-manager-local-admin';

export function getAdminKey() {
  return localStorage.getItem('mxim-admin-key') || localStorage.getItem('zlm-admin-key') || DEFAULT_KEY;
}

export function setAdminKey(key: string) {
  localStorage.setItem('mxim-admin-key', key);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      'X-Admin-Key': getAdminKey(),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `请求失败（${response.status}）`);
  }
  return response.json() as Promise<T>;
}

export const adminApi = {
  summary: () => request<Summary>('/api/admin/summary'),
  plans: (search = '') => request<{ items: Plan[] }>(`/api/admin/plans?search=${encodeURIComponent(search)}`),
  feedback: () => request<{ items: Feedback[] }>('/api/admin/feedback'),
  users: () => request<{ items: Client[] }>('/api/admin/users'),
  planStatus: (id: string, status: Plan['status']) =>
    request(`/api/admin/plans/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
  feedbackStatus: (id: string, status: Feedback['status']) =>
    request(`/api/admin/feedback/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
};
