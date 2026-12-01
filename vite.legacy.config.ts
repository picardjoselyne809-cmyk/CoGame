import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Library mode does not replace this Node variable automatically. This bundle
  // runs directly in the browser, so select React's production implementation.
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: {
    outDir: 'dist/welcome/assets',
    emptyOutDir: false,
    minify: true,
    lib: {
      entry: fileURLToPath(new URL('./src/legacy-enhancements.tsx', import.meta.url)),
      formats: ['es'],
      fileName: () => 'legacy-cursor.js',
      cssFileName: 'legacy-cursor',
    },
  },
})
