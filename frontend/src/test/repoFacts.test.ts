import { describe, expect, it } from 'vitest';
import { repoFacts } from '../../vite.config';

// The website's code explorer shows these: counted from the code at build time.
describe('the figures the build writes for the code explorer', () => {
  it('counts files, lines, endpoints, tables and tests from the code', () => {
    const facts = repoFacts() as { available: boolean; files: Record<string, number>; figures: Record<string, number> };
    expect(facts.available).toBe(true);
    expect(facts.files['frontend/src/App.tsx']).toBeGreaterThan(10);
    expect(facts.files['backend/app/main.py']).toBeGreaterThan(10);
    const f = facts.figures;
    expect(f.endpoints).toBeGreaterThan(100);
    expect(f.tables).toBeGreaterThan(10);
    expect(f.tests).toBeGreaterThan(500);
    expect(f.python_lines).toBeGreaterThan(f.endpoints);
  });
});
