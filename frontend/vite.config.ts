import { copyFileSync, mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// Real paths the single-page app answers on, besides "/". Cloudflare Pages serves `privacy.html` at `/privacy`,
// so each gets its own copy of index.html; every other path falls through to public/404.html with a 404 status.
// (A `_redirects` rewrite to /index.html doesn't work here: Pages turns it into a 308 redirect to "/".)
export const SPA_PATHS = [
  'privacy',
  'terms',
  'contact',
  'thanks',
  'auth/github/callback',
  'auth/supabase/callback',
]

function spaPathCopies(): Plugin {
  let outDir = 'dist'
  return {
    name: 'wipit-spa-path-copies',
    apply: 'build',
    configResolved(config) {
      outDir = config.build.outDir
    },
    closeBundle() {
      const index = join(outDir, 'index.html')
      for (const path of SPA_PATHS) {
        const target = join(outDir, `${path}.html`)
        mkdirSync(dirname(target), { recursive: true })
        copyFileSync(index, target)
      }
    },
  }
}

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), spaPathCopies()],
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8765',
        changeOrigin: true,
      }
    }
  }
})
