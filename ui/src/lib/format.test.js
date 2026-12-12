import { describe, it, expect, vi } from 'vitest';

import { when } from './format.js';

describe('when', () => {
  it('будущий ts показывает «только что», а не отрицательные минуты', () => {
    const future = Date.now() / 1000 + 3600;
    expect(when(future)).toBe('только что');
  });

  it('прошедшее время форматируется как раньше', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-01T12:00:00Z'));
    try {
      expect(when(Date.parse('2026-10-01T11:30:00Z') / 1000)).toBe('30 мин');
      expect(when(Date.parse('2026-10-01T10:00:00Z') / 1000)).toBe('2 ч');
    } finally {
      vi.useRealTimers();
    }
  });
});
