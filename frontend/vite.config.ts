import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    watch: {
      usePolling: true,
      interval: 300,
    },
    // 도커 환경에서는 backend:8080, 로컬(호스트)에서는 localhost:8080 사용
    proxy: { 
      '/api': {
        // @ts-ignore
        target: process.env.VITE_DEV_API_TARGET || 'http://localhost:8080',
        changeOrigin: true,
      },
      '/uploads': {
        // 첨부 이미지는 백엔드가 제공하는 로컬 저장소에서 읽는다.
        // @ts-ignore
        target: process.env.VITE_DEV_API_TARGET || 'http://localhost:8080',
        changeOrigin: true,
      },
    },
  },
});
