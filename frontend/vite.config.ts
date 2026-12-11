import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    // Same origin for the browser, so cookies need no CORS exception.
    proxy: { '/api': { target: process.env.API_URL ?? 'http://localhost:8000', xfwd: true } },
  },
  test: { environment: 'jsdom' },
})
