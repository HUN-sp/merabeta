import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Backend runs on 8000; the proxy keeps the browser on one origin (no CORS needed).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
})
