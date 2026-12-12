import { describe, it, expect, vi } from 'vitest';

import { when, viewsText, dayLabel } from './format.js';

describe('when', () => {
  it('будущий ts показывает «только что», а не отрицательные минуты', () => {
    const future = Date.now() / 1000 + 3600;
    expect(when(future)).toBe('только что');
  });

  it('английский вариант: just now, минуты и часы буквами', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-01T12:00:00Z'));
    try {
      expect(when(Date.parse('2026-10-01T12:05:00Z') / 1000, 'en')).toBe('just now');
      expect(when(Date.parse('2026-10-01T11:30:00Z') / 1000, 'en')).toBe('30m');
      expect(when(Date.parse('2026-10-01T09:00:00Z') / 1000, 'en')).toBe('3h');
    } finally {
      vi.useRealTimers();
    }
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

  it('числа и дни в английском формате', () => {
    expect(viewsText('7.07K')).toBe('7 тыс.');
    expect(viewsText('7.07K', 'en')).toBe('7K');
    expect(viewsText('1.2M', 'en')).toBe('1.2M');
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-01T12:00:00Z'));
    try {
      expect(dayLabel(Date.parse('2026-10-01T01:00:00Z') / 1000, 'en')).toBe('Today');
      expect(dayLabel(Date.parse('2026-09-30T01:00:00Z') / 1000, 'en')).toBe('Yesterday');
    } finally {
      vi.useRealTimers();
    }
  });
});
