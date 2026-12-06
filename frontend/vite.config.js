import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

const apiProxyTarget = process.env.MONITOR_DEV_API_TARGET
  || process.env.VITE_API_PROXY_TARGET
  || 'http://127.0.0.1:8012'

const wsProxyTarget = apiProxyTarget.replace(/^http/i, 'ws')

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  css: {
    preprocessorOptions: {
      scss: {
        api: 'modern-compiler'
      }
    }
  },
  build: {
    rollupOptions: {
        output: {
          manualChunks(id) {
            const normalizedId = id.replaceAll('\\', '/')
            if (normalizedId.includes('/node_modules/vue/') || normalizedId.includes('/node_modules/vue-router/') || normalizedId.includes('/node_modules/pinia/')) {
              return 'vendor-vue'
            }
            if (normalizedId.includes('/node_modules/axios/') || normalizedId.includes('/node_modules/dayjs/')) {
              return 'vendor-vue'
            }
            return undefined
          }
        }
      }
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: apiProxyTarget,
        changeOrigin: true
      },
      '/ws': {
        target: wsProxyTarget,
        ws: true
      }
    }
  }
})
