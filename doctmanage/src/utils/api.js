import axios from 'axios';
import { isCredentialUrl } from './webAuth.js';

const instance = axios.create({
  baseURL: '/api',
  timeout: 30000,
});

// 请求自动携带登录 token
instance.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('kb_token');
    if (token) {
      config.headers.Authorization = 'Bearer ' + token;
    }
    // 动态数据不命中浏览器 HTTP 缓存（后端已对动态接口返回 no-store，此处双保险）
    if (config.method === 'get') {
      config.headers['Cache-Control'] = 'no-cache';
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// 401 = 会话过期：清本地登录态并通知全站（App.vue 明说+跳登录带回跳），
// 不能只清 localStorage 让页面静默装空、守卫还以为登着。
// 凭证类接口（登录/验证码/找回）除外，由登录页自己报人话。
// 同一波过期只发一次事件，避免并发请求刷屏跳多次。
let expiredNotifiedAt = 0;
instance.interceptors.response.use(
  (response) => response,
  (error) => {
    if (
      error.response &&
      error.response.status === 401 &&
      !isCredentialUrl(error.config?.url)
    ) {
      const hadToken = !!localStorage.getItem('kb_token');
      localStorage.removeItem('kb_token');
      localStorage.removeItem('kb_user');
      const now = Date.now();
      if (hadToken && now - expiredNotifiedAt > 3000) {
        expiredNotifiedAt = now;
        const reason = error.response.data?.message || '';
        window.dispatchEvent(new CustomEvent('zhiyu:session-expired', { detail: { reason } }));
      }
    }
    return Promise.reject(error);
  }
);

export default instance;
