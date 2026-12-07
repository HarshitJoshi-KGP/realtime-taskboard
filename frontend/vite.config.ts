import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// Inside docker-compose the API is reachable as http://backend:8000, not localhost.
const backend = process.env.VITE_BACKEND_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // One rule covers REST and WebSockets (/api/v1/ws/...), hence ws: true.
      '/api': { target: backend, changeOrigin: true, ws: true },
    },
  },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})
