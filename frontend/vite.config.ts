import { readdirSync, readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

const PDFJS = 'node_modules/pdfjs-dist'

/**
 * Fonts, character maps and image decoders that PDF.js fetches when a document needs them.
 * QuickJS, its engine for the scripts inside PDFs, is left out: they never run here.
 * In development the same files are served from node_modules (see src/content/pdf.ts).
 */
function pdfData(): Plugin {
  return {
    name: 'pdf-data',
    apply: 'build',
    generateBundle() {
      const { version } = JSON.parse(readFileSync(`${PDFJS}/package.json`, 'utf8'))
      for (const folder of ['cmaps', 'iccs', 'standard_fonts', 'wasm']) {
        for (const file of readdirSync(`${PDFJS}/${folder}`)) {
          if (/quickjs/i.test(file)) continue
          this.emitFile({
            type: 'asset',
            // The version is in the path, as /assets/ is cached for good.
            fileName: `assets/pdfjs-${version}/${folder}/${file}`,
            source: readFileSync(`${PDFJS}/${folder}/${file}`),
          })
        }
      }
    },
  }
}

export default defineConfig({
  plugins: [react(), pdfData()],
  build: {
    rollupOptions: {
      output: {
        // nginx does not know .mjs, and browsers refuse a worker of an unknown type.
        assetFileNames: ({ names }) =>
          names[0]?.endsWith('.mjs') ? 'assets/[name]-[hash].js' : 'assets/[name]-[hash][extname]',
      },
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    // Same origin for the browser, so cookies need no CORS exception.
    proxy: { '/api': { target: process.env.API_URL ?? 'http://localhost:8000', xfwd: true } },
  },
  test: { environment: 'jsdom' },
})
