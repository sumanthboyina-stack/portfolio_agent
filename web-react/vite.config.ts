/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The SPA and the API share ONE origin (requirement 11): in dev the Vite server proxies /api to the API; in production Caddy does.
// changeOrigin stays false so the API sees the browser's Host/Origin (TrustedHost + the CSRF Origin check run against them).
export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: Number(process.env.WEB_PORT ?? 5173),
    strictPort: true,
    proxy: {
      '/api': {
        target: process.env.API_PROXY_TARGET ?? `http://localhost:${process.env.API_PORT ?? 8000}`,
        changeOrigin: false,
      },
    },
  },
  build: { sourcemap: false, target: 'es2022' },
  test: {
    environment: 'jsdom',
    // https so the Secure __Host-csrf cookie can be set in tests exactly as the browser sees it
    environmentOptions: { jsdom: { url: 'https://localhost/' } },
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
  },
});
