import { describe, it, expect, beforeEach } from 'vitest';
import { get } from 'svelte/store';

import { DICT, lang, setLang, t, translateServerError } from './i18n.js';

beforeEach(() => {
  setLang('ru');
});

describe('i18n', () => {
  it('словари RU и EN имеют одинаковые ключи', () => {
    expect(Object.keys(DICT.en).sort()).toEqual(Object.keys(DICT.ru).sort());
  });

  it('t() отдаёт строку активного языка и подставляет параметры', () => {
    expect(t('app.feed')).toBe('Лента');
    setLang('en');
    expect(get(lang)).toBe('en');
    expect(t('app.feed')).toBe('Feed');
    expect(t('feed.freshNew', { n: 3 })).toBe('New posts: 3');
    setLang('ru');
    expect(t('feed.freshNew', { n: 3 })).toBe('Новые публикации: 3');
  });

  it('неизвестный ключ отдаёт сам ключ, а не падает', () => {
    expect(t('no.such.key')).toBe('no.such.key');
  });

  it('серверные ошибки переводятся только в английском', () => {
    expect(translateServerError('нужно войти в профиль')).toBe('нужно войти в профиль');
    setLang('en');
    expect(translateServerError('нужно войти в профиль')).toBe('Sign in to continue');
    expect(translateServerError('канал «durov» не найден, закрыт или без постов')).toBe(
      'Channel "durov" was not found, is closed or has no posts'
    );
    expect(translateServerError('что-то своё')).toBe('что-то своё');
  });
});
