import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

// The code explorer (public/docs/index.html) is one hand-written page: a stray
// quote in its text once stopped its whole script, and nothing else noticed.
describe('the code explorer page', () => {
  it('has scripts that all parse', () => {
    const html = readFileSync(resolve(__dirname, '../../public/docs/index.html'), 'utf8');
    const scripts = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
    expect(scripts.length).toBeGreaterThan(0);
    for (const [i, code] of scripts.entries()) {
      // Parsed, never run.
      expect(() => new Function(code), `script ${i + 1}`).not.toThrow();
    }
  });
});
