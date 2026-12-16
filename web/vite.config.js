import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vuetify from 'vite-plugin-vuetify'

// The build goes where the manager serves static files from. In development,
// `npm run dev` proxies the interface to a manager running on port 8000.
export default defineConfig({
  base: '/static/app/',
  plugins: [vue(), vuetify({ autoImport: true })],
  build: { outDir: '../manager/static/app', emptyOutDir: true, chunkSizeWarningLimit: 1500 },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  test: { environment: 'node' },
})
