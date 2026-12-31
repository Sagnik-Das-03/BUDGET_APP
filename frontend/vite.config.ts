/// <reference types="vitest/config" />
import { execFileSync, execSync } from 'node:child_process'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// "v1.6" on a tagged commit, "v1.6+3" three commits later, empty without git
// (the Docker build). android/app/build.gradle.kts does the same for the app.
function version() {
  try {
    const tag = execSync('git describe --tags --match "v*"', { cwd: __dirname, stdio: ['ignore', 'pipe', 'ignore'] })
    return tag.toString().trim().replace(/-(\d+)-g[0-9a-f]+$/, '+$1')
  } catch {
    return ''
  }
}

// The docs' Versions page: every v* tag, newest first, with the points of its
// message (its "- point" lines, or else "v1.30: one thing; another"). Read
// from the tags each build, so a release only has to be tagged to show up.
export type VersionEntry = { version: string; date: string; points: string[] }
export function versionLog(): VersionEntry[] {
  try {
    const out = execFileSync('git', ['tag', '-l', 'v*', '--sort=-v:refname',
      '--format=%(refname:short)%09%(creatordate:short)%09%(contents)%1e'], { cwd: __dirname, stdio: ['ignore', 'pipe', 'ignore'] })
    return out.toString().split('\x1e').map((chunk) => chunk.trim()).filter(Boolean).map((chunk) => {
      const [version, date, ...rest] = chunk.split('\t')
      const [subject, ...body] = rest.join('\t').split(/\r?\n/)
      // "- point" lines, a wrapped line joined to the point above it; without
      // any, the subject's "; "-separated parts.
      const bullets: string[] = []
      for (const line of body) {
        if (/^\s*[-*]\s+/.test(line)) bullets.push(line.replace(/^\s*[-*]\s+/, ''))
        else if (line.trim() && bullets.length && /^\s/.test(line)) bullets[bullets.length - 1] += ' ' + line.trim()
      }
      const points = bullets.length ? bullets : subject.replace(/^v[\d.]+:\s*/, '').split(/;\s+/)
      return { version, date, points: points.map((p) => p.trim()).filter(Boolean) }
    })
  } catch {
    return []
  }
}

function versionLogFile(): Plugin {
  const json = () => JSON.stringify(versionLog())
  return {
    name: 'version-log',
    configureServer(server) {
      server.middlewares.use('/docs/versions.json', (_req, res) => {
        res.setHeader('Content-Type', 'application/json')
        res.end(json())
      })
    },
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'docs/versions.json', source: json() })
    },
  }
}

// The code explorer's figures and file tree, counted from the code each
// build, so the website (which has no server to ask) shows today's and not
// the numbers the page was written with. The running app answers the same
// from /api/docs/repo (backend/app/api/docs_live.py), live.
const SOURCE_DIRS: Record<string, string[]> = { 'backend/app': ['.py'], 'backend/tests': ['.py'], 'frontend/src': ['.ts', '.tsx', '.css'] }
export function repoFacts(root = path.resolve(__dirname, '..')) {
  const files: Record<string, number> = {}
  const walk = (rel: string, exts: string[]) => {
    for (const name of readdirSync(path.join(root, rel)).sort()) {
      const sub = `${rel}/${name}`
      if (name === '__pycache__' || name === 'node_modules') continue
      if (statSync(path.join(root, sub)).isDirectory()) walk(sub, exts)
      else if (exts.includes(path.extname(name))) files[sub] = readFileSync(path.join(root, sub), 'utf8').split('\n').length - 1
    }
  }
  try {
    for (const [rel, exts] of Object.entries(SOURCE_DIRS)) walk(rel, exts)
  } catch {
    return { available: false }
  }
  const text = (prefix: string) => Object.keys(files).filter((f) => f.startsWith(prefix) && f.endsWith('.py'))
    .map((f) => readFileSync(path.join(root, f), 'utf8')).join('\n')
  const count = (re: RegExp, s: string) => (s.match(re) ?? []).length
  const tests = Object.keys(files).filter((f) => /^backend\/tests\/test_[^/]*\.py$/.test(f))
  const sum = (keep: (f: string) => boolean) => Object.entries(files).filter(([f]) => keep(f)).reduce((t, [, n]) => t + n, 0)
  return {
    available: true, built: true, generated_at: new Date().toISOString().slice(0, 19) + 'Z', files,
    figures: {
      python_lines: sum((f) => f.startsWith('backend/app/')),
      ts_lines: sum((f) => f.startsWith('frontend/src/') && !f.endsWith('.css')),
      // @router.get(...) in api/, plus routes on the app or another router under /api.
      endpoints: count(/^@router\.(get|post|put|patch|delete)\(|^@\w+\.(get|post|put|patch|delete)\("\/api/gm,
        text('backend/app/api/') + text('backend/app/main.py')),
      tables: count(/^\s+__tablename__\s*=/gm, text('backend/app/models/')),
      tests: count(/^\s*(?:async\s+)?def\s+test_/gm, tests.map((f) => readFileSync(path.join(root, f), 'utf8')).join('\n')),
      test_files: tests.length,
    },
  }
}

function repoFactsFile(): Plugin {
  return {
    name: 'repo-facts',
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'docs/repo.json', source: JSON.stringify(repoFacts()) })
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss(), versionLogFile(), repoFactsFile()],
  define: { __APP_VERSION__: JSON.stringify(version()) },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    // VITE_POLL: docker-compose.dev.yml, where a Windows folder sends no change events.
    watch: process.env.VITE_POLL ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      // The browser's own address goes along (changeOrigin: false), so the
      // app's check of which address it was asked on, and from which page,
      // still passes (also in docker-compose.dev.yml's container).
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
    },
  },
  build: {
    outDir: 'dist',
  },
  test: {
    // A page test can take over 5 s (the default) on a busy machine, with
    // coverage on: it then failed for no reason of its own.
    testTimeout: 20_000,
    // npm run test:coverage (CI does it on every pull request). The floor: a
    // pull request that lowers it fails. Lines were 47% when it was set
    // (2026-12-30), 55%, 60% and then 63% on 2026-12-31; raise it as tests are added.
    coverage: {
      provider: 'v8',
      include: ['src/**'],
      exclude: ['src/test/**', 'src/**/*.d.ts'],
      reporter: ['text-summary'],
      thresholds: { lines: 62, statements: 58, functions: 49, branches: 48 },
    },
  },
})
