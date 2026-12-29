import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Configurable sub-path base: defaults to relative './' so the identical build works at / and /kb/.
export default defineConfig({
  base: process.env.VITE_BASE_PATH || './',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/healthz': 'http://127.0.0.1:8000',
      '/readyz': 'http://127.0.0.1:8000',
    },
  },
});
