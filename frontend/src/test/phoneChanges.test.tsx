// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { PhoneChanges } from '../components/PhoneChanges';
import type { PhoneInbox } from '../lib/types';

afterEach(cleanup);

const before = { date: '2026-12-01', description: 'Coffee', amount: 120.5, category: 'Food' };
const item = (id: string, extra: object) => ({
  id, profile: 'Asha-HDFC', received_at: 0, profile_exists: true, duplicate: null, currency: null, now: null, problem: '', ...extra,
}) as unknown as PhoneInbox['items'][number];

test('an edit shows what changes, and what changed here since', () => {
  const answer = vi.fn();
  render(<PhoneChanges busy={false} answer={answer} items={[
    item('a', { change: { kind: 'edit', transaction_id: 'T1', before, after: { ...before, category: 'Eating out' } },
      now: { ...before, description: 'Coffee at work' } }),
  ]} />);
  expect(screen.getByText('Eating out')).toBeTruthy();
  expect(screen.getByText(/Changed here since the phone saw it/).textContent).toContain('Description Coffee at work');
  fireEvent.click(screen.getByLabelText('Accept the change to Coffee'));
  expect(answer).toHaveBeenCalledWith(['a'], true);
});

test("one that can't be made can only be declined", () => {
  render(<PhoneChanges busy={false} answer={vi.fn()} items={[
    item('b', { change: { kind: 'delete', transaction_id: 'T2', before }, problem: "It isn't there any more." }),
  ]} />);
  expect(screen.getByText("It isn't there any more.")).toBeTruthy();
  expect((screen.getByLabelText('Accept the change to Coffee') as HTMLButtonElement).disabled).toBe(true);
});

test('a delete asks once more before it goes', async () => {
  const answer = vi.fn();
  render(<PhoneChanges busy={false} answer={answer} items={[item('c', { change: { kind: 'delete', transaction_id: 'T3', before } })]} />);
  fireEvent.click(screen.getByLabelText('Accept the change to Coffee'));
  expect(answer).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole('button', { name: 'Delete' }));
  await vi.waitFor(() => expect(answer).toHaveBeenCalledWith(['c'], true));
});
