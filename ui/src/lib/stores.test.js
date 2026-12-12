import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { get } from 'svelte/store';

// localStorage в node нет: ставим минимальную заглушку до загрузки стора,
// иначе очередь офлайн-изменений физически некуда складывать.
vi.hoisted(() => {
  const data = new Map();
  globalThis.localStorage = {
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: (key) => data.delete(key),
    clear: () => data.clear(),
  };
  globalThis.document = {
    hidden: false,
    documentElement: { dataset: {} },
    getElementById: () => null,
  };
});

vi.mock('./api.js', () => ({
  api: {
    state: vi.fn(),
    mergeState: vi.fn(),
    setSubscription: vi.fn(),
    tgSubscribe: vi.fn(),
    readPosts: vi.fn(),
    setSaved: vi.fn(),
    collections: vi.fn(),
    avatars: vi.fn(),
    saveSettings: vi.fn(),
  },
}));

import { api } from './api.js';
import {
  session,
  subs,
  reads,
  settings,
  stateReady,
  syncStatus,
  avatars,
  setSubscription,
  markRead,
  queueSaved,
  pendingSavedOverlay,
  drainStateOps,
  loadAccountState,
  pullState,
  saveSettings,
  renewAvatar,
  applyState,
} from './stores.js';

const PRIVATE = 'private:-1001234567890';

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  session.set({ username: 'alice' });
  subs.set([]);
  reads.set(new Set());
  settings.set({ theme: 'gruvbox', mode: 'dark', font: 'mono' });
  stateReady.set(false);
  syncStatus.set(null);
  avatars.set(new Map());
  api.collections.mockResolvedValue({ collections: [] });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('очередь синхронизации', () => {
  it('частную отписку отправляет в tg-маршрут, а не в публичный', async () => {
    stateReady.set(true);
    subs.set([PRIVATE, 'alpha']);
    api.tgSubscribe.mockResolvedValue({ ok: true });
    setSubscription(PRIVATE, false);
    await drainStateOps();
    expect(api.tgSubscribe).toHaveBeenCalledWith(PRIVATE, false);
    expect(api.setSubscription).not.toHaveBeenCalled();
    expect(get(subs)).toEqual(['alpha']);
  });

  it('отклонённую сервером операцию снимает с головы очереди и продолжает работу', async () => {
    stateReady.set(true);
    const refused = new Error('Отметок больше 20 000');
    refused.status = 409;
    api.readPosts.mockRejectedValueOnce(refused);
    api.readPosts.mockResolvedValue({ subs: [], reads: ['alpha/2'] });
    markRead('alpha/1');
    markRead('alpha/2');
    await drainStateOps();
    expect(api.readPosts).toHaveBeenCalledTimes(2);
    expect(JSON.parse(localStorage.getItem('koloda.pending'))).toEqual([]);
    expect(get(syncStatus).message).toContain('Очередь продолжит работу');
  });

  it('сохранение уходит той же очередью и висит в оверлее до отправки', async () => {
    stateReady.set(true);
    api.setSaved.mockResolvedValue({ saved: true });
    queueSaved('alpha', 5, true);
    expect(pendingSavedOverlay().get('alpha/5')).toBe(true);
    await drainStateOps();
    expect(api.setSaved).toHaveBeenCalledWith('alpha', 5, true);
    expect(pendingSavedOverlay().size).toBe(0);
  });

  it('очередь чужого профиля не применяется к новому входу', async () => {
    localStorage.setItem('koloda.pendingOwner', 'alice');
    localStorage.setItem(
      'koloda.pending',
      JSON.stringify([{ type: 'subscription', channel: 'чужой_канал', subscribed: true }])
    );
    session.set({ username: 'bob' });
    api.state.mockResolvedValue({ subs: [], reads: [] });
    await loadAccountState();
    expect(JSON.parse(localStorage.getItem('koloda.pending'))).toEqual([]);
    expect(get(subs)).toEqual([]);
  });

  it('легаси-состояние браузера читается и уходит в слияние один раз', async () => {
    localStorage.setItem('koloda.subs', JSON.stringify(['legacychan']));
    localStorage.setItem('koloda.reads', JSON.stringify(['legacychan/3']));
    api.mergeState.mockResolvedValue({ subs: ['legacychan'], reads: ['legacychan/3'] });
    await loadAccountState({ migrate: true });
    expect(api.mergeState).toHaveBeenCalledWith({ subs: ['legacychan'], reads: ['legacychan/3'] });
    expect(localStorage.getItem('koloda.migrated')).toBe('1');
    expect(get(stateReady)).toBe(true);
  });

  it('pullState не откатывает операцию, отправленную пока летел GET состояния', async () => {
    stateReady.set(true);
    subs.set(['alpha']);
    reads.set(new Set());
    const slow = deferred();
    api.state.mockReturnValueOnce(slow.promise);
    api.readPosts.mockResolvedValue({ subs: ['alpha'], reads: ['alpha/1'] });
    const pulling = pullState();
    markRead('alpha/1');
    await drainStateOps();
    slow.resolve({ subs: ['alpha'], reads: [] });
    expect(await pulling).toBe(false);
    expect(get(reads).has('alpha/1')).toBe(true);
  });

  it('pullState спрашивает состояние по версии и принимает unchanged', async () => {
    stateReady.set(true);
    applyState({ subs: ['alpha'], reads: [], version: 7 });
    api.state.mockResolvedValue({ unchanged: true, version: 7 });
    expect(await pullState()).toBe(false);
    expect(api.state).toHaveBeenCalledWith(7);
    expect(get(subs)).toEqual(['alpha']);
  });

  it('дельта отметок применяется к стору без полного списка', async () => {
    applyState({ applied: ['alpha/9', 'alpha/8'], unread: false, version: 9 });
    expect(get(reads).has('alpha/9')).toBe(true);
    applyState({ applied: ['alpha/8'], unread: true, version: 10 });
    expect(get(reads).has('alpha/8')).toBe(false);
    expect(get(reads).has('alpha/9')).toBe(true);
  });

  it('pullState восстанавливает готовность после неудачного входа', async () => {
    stateReady.set(false);
    api.state.mockResolvedValue({ subs: ['alpha'], reads: [] });
    expect(await pullState()).toBe(true);
    expect(get(stateReady)).toBe(true);
    expect(get(subs)).toEqual(['alpha']);
  });

  it('поздний ответ старых настроек не откатывает более новое изменение', async () => {
    const first = deferred();
    const second = deferred();
    api.saveSettings.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const one = saveSettings({ theme: 'dracula' });
    const two = saveSettings({ mode: 'light' });
    second.resolve({ settings: { theme: 'dracula', mode: 'light', font: 'mono' } });
    await two;
    first.resolve({ settings: { theme: 'github', mode: 'dark', font: 'mono' } });
    await one;
    expect(get(settings)).toEqual({ theme: 'dracula', mode: 'light', font: 'mono' });
  });

  it('renewAvatar после той же ссылки не помечает канал обработанным навсегда', async () => {
    const now = vi.spyOn(Date, 'now');
    now.mockReturnValue(1000000);
    api.avatars.mockResolvedValueOnce({ avatars: { chan1: 'https://cdn/old.jpg' } });
    await renewAvatar('chan1', 'https://cdn/old.jpg');
    now.mockReturnValue(1000000 + 61000);
    api.avatars.mockResolvedValueOnce({ avatars: { chan1: 'https://cdn/new.jpg' } });
    await renewAvatar('chan1', 'https://cdn/old.jpg');
    expect(api.avatars).toHaveBeenCalledTimes(2);
    await renewAvatar('chan1', 'https://cdn/old.jpg');
    expect(api.avatars).toHaveBeenCalledTimes(2);
  });
});
