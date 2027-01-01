// @vitest-environment jsdom
// Choosing a model for a feature starts it first: while it does, the row says
// so, and a file this computer can't start is refused with the server's words.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
const REFUSED = "The model web_build can't be started on this computer's processor (CPU): choose another model on the Admin page.";
const server = vi.hoisted(() => ({ release: () => {} }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../lib/api', () => {
  const model = (key: string) => ({ key, name: key, sha256: 'ab', tasks: [], size: 1e9, runs_on: 'cpu', here: true, file: `${key}.litertlm` });
  const models = { runtime: true, models: [model('small'), model('web_build')], tasks: [{ task: 'query_parse', name: 'Ask and training', chosen: 'small' },
    { task: 'train', name: 'AI training', chosen: null, same_as: 'Ask, AI search and Quick add' }] };
  return {
    api: {
      aiModels: async () => models,
      modelRunsOn: (key: string, where: string) => new Promise((ok, fail) => {
        server.release = () => (where === 'cpu' ? ok(models) : fail(new Error(`${key} can't be started on the graphics chip.`)));
      }),
      chooseTaskModel: (_: string, key: string | null) => new Promise((ok, fail) => {
        server.release = () => (key === 'web_build' ? fail(new Error(REFUSED)) : ok(models));
      }),
    },
  };
});
const { AiModelsCard } = await import('../components/AiModelsCard');

afterEach(cleanup);

describe('choosing an AI model', () => {
  it('says it is checking, then shows why a model that cannot start was refused', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AiModelsCard /></QueryClientProvider>);
    const pick = await screen.findByLabelText('Model for Ask and training');
    fireEvent.change(pick, { target: { value: 'web_build' } });
    expect((await screen.findByRole('status')).textContent).toContain('Checking it starts on this computer');
    expect((pick as HTMLSelectElement).disabled).toBe(true);
    server.release();
    expect(await screen.findByText(REFUSED)).toBeTruthy();
    expect(screen.queryByText(/Checking it starts/)).toBeNull();
  });

  it("shows AI training using Ask's model until it has its own", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AiModelsCard /></QueryClientProvider>);
    const training = await screen.findByLabelText('Model for AI training') as HTMLSelectElement;
    expect(training.selectedOptions[0].textContent).toBe('Same as Ask, AI search and Quick add');
  });

  it('lets each model run on the processor or the graphics chip, checking it starts there', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AiModelsCard /></QueryClientProvider>);
    const where = await screen.findByLabelText('Where web_build runs') as HTMLSelectElement;
    expect(where.value).toBe('cpu');
    fireEvent.change(where, { target: { value: 'gpu' } });
    expect((await screen.findByText('Checking it starts there…'))).toBeTruthy();
    server.release();
    expect(await screen.findByText("web_build can't be started on the graphics chip.")).toBeTruthy();
  });
});

