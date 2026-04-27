import axios from 'axios';

// B4 mitigation (2026-04-27):
// VITE_ACP_API_KEY was previously baked unconditionally into the client
// bundle, making it extractable by anyone who downloaded /assets/index-*.js.
// We now only attach the header if the operator has explicitly opted in,
// AND we send credentials so the dashboard's session-cookie auth path is
// the primary auth signal. Browser users authenticate via /auth/google
// (session); SDK / server-to-server callers continue to send X-API-Key.
//
// TODO(security): full mitigation is to migrate every dashboard route from
//   `Depends(require_api_key)` to `Depends(require_auth)` for browser-facing
//   endpoints, then strip the bundle key entirely. Tracked as a follow-up.
const API_KEY = import.meta.env.VITE_ACP_API_KEY || '';

const headers: Record<string, string> = {};
if (API_KEY) {
  headers['X-API-Key'] = API_KEY;
}

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '',
  withCredentials: true,
  headers,
});

api.interceptors.response.use(
  (res) => res,
  (err) => {
    // Redirect to login on session-auth 401 (HTML response) but not on
    // API-key 401 (those endpoints just need X-API-Key, no human flow).
    const status = err?.response?.status;
    const path = err?.response?.config?.url || '';
    const wwwAuth = err?.response?.headers?.['www-authenticate'] || '';
    if (status === 401 && !path.includes('/api/agents/') && !wwwAuth.includes('X-API-Key')) {
      const target = `/auth/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
      if (window.location.pathname !== '/auth/login') {
        window.location.assign(target);
      }
    }
    return Promise.reject(err);
  }
);

export default api;
