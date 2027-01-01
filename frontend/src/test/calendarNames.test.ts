import { describe, expect, it } from 'vitest';
import { calendarMonth, nameInMonth, namedForThisMonth } from '../lib/billsCalendar';
import type { RecurringPayment } from '../lib/types';

describe("a payment's name in a later month", () => {
  it('moves the month in it on, a year over December', () => {
    // Paid on 1 December for November: January's is for December, February's for January.
    expect(nameInMonth('Paycheck November', '2026-12-01', 2027, 0)).toBe('Paycheck December');
    expect(nameInMonth('Paycheck November', '2026-12-01', 2027, 1)).toBe('Paycheck January');
    expect(nameInMonth('Paycheck November', '2026-12-01', 2026, 11)).toBe('Paycheck November');  // its own month
  });

  it('keeps how it was written, and moves a year next to it', () => {
    expect(nameInMonth('SALARY NOV 2026', '2026-12-01', 2027, 1)).toBe('SALARY JAN 2027');
    expect(nameInMonth('Salary for Dec, 2026', '2027-01-01', 2027, 1)).toBe('Salary for Jan, 2027');
    expect(nameInMonth('2026 Dec rent', '2026-12-05', 2027, 0)).toBe('2027 Jan rent');
    expect(nameInMonth('Pay Aug', '2026-08-30', 2026, 8)).toBe('Pay Sep');
    expect(nameInMonth('Pay Sept', '2026-09-30', 2026, 10)).toBe('Pay Nov');
    expect(nameInMonth('pay august', '2026-08-30', 2026, 8)).toBe('pay september');
  });

  it('leaves a name without a month alone, and words that only start like one', () => {
    expect(nameInMonth('Flat Rent', '2026-12-02', 2027, 0)).toBe('Flat Rent');
    expect(nameInMonth('Decathlon', '2026-12-02', 2027, 0)).toBe('Decathlon');
    expect(nameInMonth('Marriott stay', '2026-12-02', 2027, 0)).toBe('Marriott stay');
  });
});

describe('the calendar', () => {
  it('names each month ahead for its own month', () => {
    const pay: RecurringPayment = { key: 'pay', kind: 'income', name: 'Paycheck November', category: 'Salary', amount: 84000,
      was: null, day: 1, status: 'paid', last_date: '2026-12-01', months: 6 };
    expect(calendarMonth([pay], [], 2027, 0, '2026-12-30').get(1)![0].name).toBe('Paycheck December');
    expect(calendarMonth([pay], [], 2027, 2, '2026-12-30').get(1)![0].name).toBe('Paycheck February');
    expect(calendarMonth([pay], [], 2026, 11, '2026-12-30').get(1)![0].name).toBe('Paycheck November');
  });
});

describe('a missing paycheck offered on Transactions', () => {
  const pay = { amount: 90000, description: 'Paycheck November', last_date: '2026-12-01', category: 'Salary', account: 'SBI', occurrences: 6 };
  it('is named for this month, not copied from the last one', () => {
    expect(namedForThisMonth(pay, '2027-01-05').description).toBe('Paycheck December');
  });
  it('keeps the name in the month it was last paid, and a name with no month', () => {
    expect(namedForThisMonth(pay, '2026-12-20')).toBe(pay);
    const plain = { ...pay, description: 'Salary' };
    expect(namedForThisMonth(plain, '2027-01-05')).toBe(plain);
  });
  it('moves a year written with it', () => {
    expect(namedForThisMonth({ ...pay, description: 'Salary Nov 2026' }, '2027-01-05').description).toBe('Salary Dec 2026');
    expect(namedForThisMonth({ ...pay, description: 'Salary Dec 2026', last_date: '2026-12-31' }, '2027-01-05').description).toBe('Salary Jan 2027');
  });
});

