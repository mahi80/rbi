import axios from 'axios';

const API_KEY = import.meta.env.VITE_ACP_API_KEY || '';

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '',
  headers: {
    'X-API-Key': API_KEY,
  },
});

api.interceptors.response.use(
  (res) => res,
  (err) => {
    // Auth is handled at nginx proxy level — no client-side redirect needed
    return Promise.reject(err);
  }
);

export default api;
