import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import vueDevTools from 'vite-plugin-vue-devtools'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const backend = env.VITE_BACKEND_URL || 'http://localhost:8000'
  const proxy = { '/api': backend, '/ws': { target: backend, ws: true } }
  return {
    plugins: [
      vue(), 
      tailwindcss(),
      // vueDevTools(),
    ],
    server: { proxy },
    preview: { proxy },
  }
})
