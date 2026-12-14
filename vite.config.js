import { defineConfig } from 'vite';

export default defineConfig({
  server: {
    host: '127.0.0.1',
    port: Number(process.env.NQ_PORT || 5173),
    strictPort: true,
    allowedHosts: true,
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${Number(process.env.NQ_API_PORT || 3001)}`,
        changeOrigin: true,
      },
    },
  },
  define: {
    __NQ_E2E__: JSON.stringify(process.env.NQ_E2E === '1'),
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    allowedHosts: true,
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${Number(process.env.NQ_API_PORT || 3001)}`,
        changeOrigin: true,
      },
    },
  },
});
