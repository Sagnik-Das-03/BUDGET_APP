import { execSync } from 'node:child_process'
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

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

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  define: { __APP_VERSION__: JSON.stringify(version()) },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
  build: {
    outDir: 'dist',
  },
})
