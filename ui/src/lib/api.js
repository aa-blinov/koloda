// The client of the Koloda API. Every call of the interface goes through here,
// so the shape of an answer is written down in one place.
import { translateServerError } from './i18n.js';

async function request(url, options = {}) {
  // signal от вызывающего (отмена устаревшего запроса) и таймаут складываются
  // в один внутренний контроллер: зависшее соединение иначе держало экран в
  // загрузке бесконечно, а отменённый запрос продолжал выполняться на сервере.
  const { signal, timeout = 45000, ...rest } = options;
  let controller = null;
  let timer = null;
  let timedOut = false;
  let finalSignal = signal;
  if (timeout) {
    controller = new AbortController();
    finalSignal = controller.signal;
    if (signal) {
      if (signal.aborted) controller.abort();
      else signal.addEventListener('abort', () => controller.abort(), { once: true });
    }
    timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeout);
  }
  let response;
  try {
    response = await fetch(url, {
      credentials: 'same-origin',
      ...rest,
      signal: finalSignal,
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    });
  } catch (err) {
    if (timedOut) {
      const error = new Error(translateServerError('Сервис не отвечает вовремя. Попробуй ещё раз.'));
      error.name = 'TimeoutError';
      throw error;
    }
    throw err;
  } finally {
    if (timer) clearTimeout(timer);
  }
  let data = null;
  try {
    data = await response.json();
  } catch (err) {
    data = null;
  }
  if (!response.ok) {
    const error = new Error(translateServerError((data && data.error) || 'Сервис не отвечает'));
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

const get = (url, options = {}) => request(url, { ...options, method: 'GET' });
const post = (url, body, options = {}) =>
  request(url, { ...options, method: 'POST', body: JSON.stringify(body ?? {}) });
const put = (url, body, options = {}) =>
  request(url, { ...options, method: 'PUT', body: JSON.stringify(body ?? {}) });
const del = (url, body, options = {}) =>
  request(url, { ...options, method: 'DELETE', body: JSON.stringify(body ?? {}) });

export const api = {
  // Профиль
  me: () => get('/api/auth/me'),  // ответ: { account: {...} }
  login: (username, password) => post('/api/auth/login', { username, password }),
  register: (username, password, email) => post('/api/auth/register', { username, password, email }),
  logout: () => post('/api/auth/logout'),
  verifyEmail: (token) => post('/api/auth/verify', { token }),
  setEmail: (password, email) => post('/api/auth/email', { password, email }),
  resendVerification: (email) => post('/api/auth/resend-verification', { email }),
  forgot: (email) => post('/api/auth/forgot', { email }),
  resetPassword: (token, password) => post('/api/auth/reset', { token, password }),

  // Состояние профиля
  state: (version) => get('/api/state' + (typeof version === 'number' && version > 0 ? '?v=' + version : '')),
  mergeState: (body) => post('/api/state/merge', body),
  readPosts: (posts, unread) => post('/api/state/read', { posts, unread }),
  setSubscription: (channel, subscribed) => post('/api/state/subscription', { channel, subscribed }),
  exportState: () => get('/api/state/export'),
  settings: () => get('/api/settings'),
  saveSettings: (settings) => put('/api/settings', settings),

  // Лента
  feed: (params, options) => get('/api/feed?' + new URLSearchParams(params), options),
  preview: (params, options) => get('/api/preview?' + new URLSearchParams(params), options),
  history: () => get('/api/history'),

  // Каталог
  catalog: (params, options) => get('/api/catalog?' + new URLSearchParams(params), options),
  categories: () => get('/api/categories'),
  avatars: (channels, fresh = false) =>
    get('/api/avatars?channels=' + encodeURIComponent(channels.join(',')) + (fresh ? '&fresh=1' : '')),
  check: (channel) => get('/api/check?c=' + encodeURIComponent(channel)),

  // Сохранённое
  saved: (params, options) => get('/api/saved?' + new URLSearchParams(params), options),
  setSaved: (channel, msg_id, on) => post('/api/saved', { channel, msg_id, on }),

  // Коллекции
  collections: () => get('/api/collections'),
  saveCollection: (body) => post('/api/collections/save', body),
  deleteCollection: (id) => post('/api/collections/delete', { id }),

  // Медиа
  media: (post) => get('/api/media?post=' + encodeURIComponent(post)),

  // Telegram
  tgStatus: () => get('/api/tg/status'),
  tgChannels: () => get('/api/tg/channels'),
  tgLinkStart: () => post('/api/tg/link/start'),
  tgLinkPoll: (token) => post('/api/tg/link/poll', { token }),
  tgLinkCancel: (token) => post('/api/tg/link/cancel', { token }),
  tgSubscribe: (channel, subscribed) => post('/api/tg/subscribe', { channel, subscribed }),
  // Серверные таймауты этих маршрутов — до 180 секунд на операцию.
  tgSync: () => post('/api/tg/sync', {}, { timeout: 240000 }),
  tgDiscover: () => post('/api/tg/discover', {}, { timeout: 200000 }),
  tgUnlink: () => post('/api/tg/unlink'),
};

export default api;
