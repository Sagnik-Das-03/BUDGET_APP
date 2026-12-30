import { describe, expect, it } from 'vitest';
import { calendarMonth, yearlyCosts } from '../lib/billsCalendar';
import type { OccasionalPayment, RecurringPayment } from '../lib/types';

const monthly = (name: string, day: number, extra: Partial<RecurringPayment> = {}): RecurringPayment => ({
  key: name, kind: 'bill', name, category: 'Bills', amount: 500, was: null, day, status: 'due', last_date: '2026-11-05', months: 6, ...extra,
});
const occasional = (name: string, next: string, every: 3 | 12, extra: Partial<OccasionalPayment> = {}): OccasionalPayment => ({
  key: name, kind: 'bill', name, category: 'Insurance', amount: 12000, every, next_date: next, status: 'upcoming', last_date: '2026-03-10', times: 2, ...extra,
});
const names = (days: Map<number, { name: string; state: string }[]>, day: number) => (days.get(day) ?? []).map((e) => `${e.name}:${e.state}`);

describe('the bills calendar', () => {
  it('puts each monthly payment on its day: paid on the day it was paid, late once its day has passed', () => {
    const days = calendarMonth([
      monthly('Rent', 5, { status: 'paid', last_date: '2026-12-03' }),
      monthly('Phone', 10),
      monthly('Gym', 28),
    ], [], 2026, 11, '2026-12-20');
    expect(names(days, 3)).toEqual(['Rent:paid']);
    expect(names(days, 10)).toEqual(['Phone:late']);
    expect(names(days, 28)).toEqual(['Gym:expected']);
  });

  it("puts a payment due on the 31st on a shorter month's last day", () => {
    expect(names(calendarMonth([monthly('Card', 31)], [], 2027, 1, '2026-12-20'), 28)).toEqual(['Card:expected']);
  });

  it('shows a later month as all still to come', () => {
    const days = calendarMonth([monthly('Rent', 5, { status: 'paid', last_date: '2026-12-03' })], [], 2027, 0, '2026-12-20');
    expect(names(days, 5)).toEqual(['Rent:expected']);
  });

  it('puts a payment every few months on its next date and every 3 or 12 months after, nowhere else', () => {
    const quarterly = [occasional('Water', '2027-01-15', 3)];
    expect(names(calendarMonth([], quarterly, 2027, 0, '2026-12-20'), 15)).toEqual(['Water:expected']);
    expect(calendarMonth([], quarterly, 2027, 1, '2026-12-20').size).toBe(0);
    expect(names(calendarMonth([], quarterly, 2027, 3, '2026-12-20'), 15)).toEqual(['Water:expected']);
    expect(names(calendarMonth([], [occasional('Car insurance', '2027-03-10', 12)], 2027, 2, '2026-12-20'), 10)).toEqual(['Car insurance:expected']);
  });

  it('shows a yearly payment made this month as paid, and one that is overdue as late', () => {
    expect(names(calendarMonth([], [occasional('Car insurance', '2027-12-02', 12, { status: 'paid', last_date: '2026-12-02' })], 2026, 11, '2026-12-20'), 2))
      .toEqual(['Car insurance:paid']);
    expect(names(calendarMonth([], [occasional('Car insurance', '2026-12-02', 12, { status: 'missing' })], 2026, 11, '2026-12-20'), 2))
      .toEqual(['Car insurance:late']);
  });
});

describe('what the bills cost a year', () => {
  it('ranks every bill by its yearly cost, leaving out savings and income', () => {
    const rows = yearlyCosts(
      [monthly('Streaming', 1, { amount: 649 }), monthly('Rent', 5, { amount: 15000 }), monthly('SIP', 5, { kind: 'set_aside', amount: 5000 })],
      [occasional('Car insurance', '2027-03-10', 12, { amount: 24000 })],
    );
    expect(rows.map((r) => [r.name, r.yearly])).toEqual([['Rent', 180000], ['Car insurance', 24000], ['Streaming', 7788]]);
    expect(rows.reduce((t, r) => t + r.share, 0)).toBeCloseTo(1);
  });
});
