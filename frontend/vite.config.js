import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const proxy = { '/api': env.VITE_BACKEND_URL || 'http://localhost:8000' }
  return {
    plugins: [vue(), tailwindcss()],
    server: { proxy },
    preview: { proxy },
  }
})
