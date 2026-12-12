import { describe, it, expect, vi, beforeEach } from 'vitest';

import { api } from './api.js';

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('api request', () => {
  it('передаёт сигнал отмены вызывающего в fetch (вместе с таймаутом)', async () => {
    const fetchMock = vi.fn(async (url, options) => {
      expect(options.signal).toBeInstanceOf(AbortSignal);
      return { ok: true, json: async () => ({ posts: [] }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    const controller = new AbortController();
    await api.feed(new URLSearchParams({ channels: 'alpha' }), { signal: controller.signal });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toContain('/api/feed?');
  });

  it('истёкший таймаут даёт TimeoutError, а не AbortError', async () => {
    vi.stubGlobal(
      'fetch',
      (url, options) =>
        new Promise((resolve, reject) => {
          options.signal.addEventListener('abort', () => {
            const err = new Error('aborted');
            err.name = 'AbortError';
            reject(err);
          });
        })
    );
    await expect(api.feed(new URLSearchParams({ channels: 'alpha' }), { timeout: 20 })).rejects.toMatchObject({
      name: 'TimeoutError',
    });
  });

  it('отмена вызывающим остаётся AbortError', async () => {
    const controller = new AbortController();
    vi.stubGlobal(
      'fetch',
      (url, options) =>
        new Promise((resolve, reject) => {
          options.signal.addEventListener('abort', () => {
            const err = new Error('aborted');
            err.name = 'AbortError';
            reject(err);
          });
        })
    );
    const pending = api.feed(new URLSearchParams({ channels: 'alpha' }), { signal: controller.signal });
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
  });
});
