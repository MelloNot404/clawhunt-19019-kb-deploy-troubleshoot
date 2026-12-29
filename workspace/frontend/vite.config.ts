import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// BUG 2: hardcoded root base path breaks JS/CSS loading when deployed behind /kb/
export default defineConfig({
  base: '/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
});
