import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The FastAPI app serves `dist/` at "/" (SPA fallback) and the API under /api/v1 on the same origin.
// In development the API runs on :8000 and is proxied.
// `npm run dev:mock` (mode "mock") answers /api/v1 from an in-memory mock for local UI checks only;
// the mock is never part of a production build (see src/main.tsx).
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  define: {
    __MOCK__: JSON.stringify(mode === 'mock'),
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
    target: 'es2020',
  },
}));
