import { describe, expect, it } from 'vitest';
import { dateLabel, money, num, pct, shares, signClass } from './format';

describe('format', () => {
  it('keeps unknown values unknown', () => {
    for (const f of [money, pct, num, shares]) expect(f(null)).toBe('—');
    expect(money(undefined)).toBe('—');
  });
  it('formats currency, percent and shares', () => {
    expect(money(1234.5)).toBe('$1,234.50');
    expect(money(-12.3)).toBe('-$12.30');
    expect(money(2_500_000, { compact: true })).toBe('$2.50M');
    expect(pct(12.345)).toBe('12.3%');
    expect(pct(2, 1, true)).toBe('+2.0%');
    expect(shares(10.12345)).toBe('10.1235');
  });
  it('formats dates without a time-zone shift', () => {
    expect(dateLabel('2026-12-01')).toBe('Dec 1, 2026');
    expect(dateLabel('2026-12-01T23:59:59Z')).toBe('Dec 1, 2026');
    expect(dateLabel(null)).toBe('—');
  });
  it('colours by sign', () => {
    expect([signClass(1), signClass(-1), signClass(0), signClass(null)]).toEqual(['pos', 'neg', 'flat', 'flat']);
  });
});
