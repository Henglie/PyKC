// 后端 API 封装
async function jsonOf(resp) {
  if (!resp.ok) {
    let detail = '';
    try { detail = (await resp.json()).error || ''; } catch { /* ignore */ }
    throw new Error(`${resp.status} ${detail}`);
  }
  return resp.json();
}

export const api = {
  version: () => fetch('/api/version').then(jsonOf),
  tools: () => fetch('/api/tools?refresh=1').then(jsonOf),

  createJob(file) {
    const fd = new FormData();
    fd.append('file', file, file.name);
    return fetch('/api/job', { method: 'POST', body: fd }).then(jsonOf);
  },
  startJob(id, opts) {
    return fetch(`/api/job/${id}/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(opts || { mode: 'auto' }),
    }).then(jsonOf);
  },
  cancelJob: (id) => fetch(`/api/job/${id}/cancel`, { method: 'POST' }).then(jsonOf),
  cleanupJob: (id) => fetch(`/api/job/${id}/cleanup`, { method: 'POST' }).then(jsonOf),
  job: (id) => fetch(`/api/job/${id}`).then(jsonOf),
  jobs: () => fetch('/api/jobs').then(jsonOf),
  preview: (id) => fetch(`/api/job/${id}/preview`).then(jsonOf),
  eventsUrl: (id) => `/api/job/${id}/events`,
  downloadUrl: (id, which) => `/api/job/${id}/download/${which}`,
};
