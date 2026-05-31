import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 개발 시 /api 요청을 FastAPI(localhost:8000)로 프록시 → CORS 없이 단일 출처로 개발.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
  build: {
    // recharts(+d3)는 본질적으로 ~525kB(gzip ~150kB) — 단일 사용자 로컬 MVP엔 충분.
    // 별도 vendor 청크로 분리하고 경고 한계는 그에 맞춰 상향(코드분할 회피, 의도 명시).
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        manualChunks: {
          react: ['react', 'react-dom'],
          recharts: ['recharts'],
        },
      },
    },
  },
})
