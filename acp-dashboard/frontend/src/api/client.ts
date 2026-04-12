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
    // Only redirect to login for auth-specific 401s, not API-key endpoints
    // API-key 401s are expected — those endpoints need X-API-Key header
    return Promise.reject(err);
  }
);

export default api;
