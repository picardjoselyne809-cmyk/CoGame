import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Keep Python pages and APIs on the same browser origin while developing.
const backend = 'http://127.0.0.1:8765'
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  base: '/welcome/',
  build: { outDir: 'dist/welcome', emptyOutDir: true },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '^/welcome/assets/legacy-cursor\\.(js|css)$': { target: backend },
      '^/(workbench(?:[/?]|$)|workbench\\.(?:js|css)|intake(?:[/?]|$)|tasks(?:[/?]|$)|examples/|task/|interaction/|model/|report/|experiment/|solver/|audit/|roles$|preview$|import$|confirm$)': {
        target: backend,
      },
    },
  },
})
