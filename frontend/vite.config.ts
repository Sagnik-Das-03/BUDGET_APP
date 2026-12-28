import { execFileSync, execSync } from 'node:child_process'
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

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss(), versionLogFile()],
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
})
