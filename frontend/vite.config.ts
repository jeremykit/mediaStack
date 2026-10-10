import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    // tsconfig.json declares the "@/*" -> "./src/*" paths, so Vite must implement it too.
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'https://media.jidan.cool',
        changeOrigin: true,
        secure: false
      }
    }
  }
})
