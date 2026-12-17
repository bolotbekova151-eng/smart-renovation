const API_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

async function request(path, options = {}) {
  const response = await fetch(`${API_URL}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json') ? await response.json() : await response.text();
  if (!response.ok) {
    const message = typeof payload === 'object' ? (payload.error?.message || payload.detail || payload.message || 'Ошибка сервера') : payload;
    throw new Error(Array.isArray(message) ? message.map((x) => x.msg || JSON.stringify(x)).join('; ') : String(message));
  }
  return payload;
}

export const api = {
  health: () => request('/health'),
  rooms: () => request('/rooms'),
  surfaces: () => request('/surfaces'),
  materials: (surface) => request(`/materials${surface ? `?surface=${encodeURIComponent(surface)}` : ''}`),
  recommendations: (materialId) => request(`/materials/recommendations?material_id=${materialId}`),
  estimate: (body) => request('/estimate', { method: 'POST', body: JSON.stringify(body) }),
  recognize: async (file) => {
    const form = new FormData(); form.append('file', file);
    const response = await fetch(`${API_URL}/recognize-estimate`, { method: 'POST', body: form });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || 'Не удалось распознать файл');
    return payload;
  },
  checkLines: (lines, declared) => request('/check-lines', { method: 'POST', body: JSON.stringify({ lines, declared_total_kgs: declared }) }),
  chat: (question, context, history) => request('/chat', { method: 'POST', body: JSON.stringify({ question, context, history }) }),
  checkText: (text) => request('/check-text', { method: 'POST', body: JSON.stringify({ text }) }),
  checkEstimate: async (file, roomType, area) => {
    const form = new FormData(); form.append('file', file);
    if (roomType) form.append('room_type', roomType);
    if (area) form.append('area_m2', String(area));
    const response = await fetch(`${API_URL}/check-estimate`, { method: 'POST', body: form });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || payload.detail || 'Не удалось проверить PDF');
    return payload;
  },
};
