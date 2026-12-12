import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { articleDataVersion } from './scripts/build-articles.mjs'

let dataVersion = 'dev'
try {
  dataVersion = articleDataVersion()
} catch {
  dataVersion = `dev-${Date.now().toString(36)}`
}

export default defineConfig({
  base: './',
  plugins: [react()],
  define: {
    __DATA_VERSION__: JSON.stringify(dataVersion),
  },
  build: {
    target: 'es2020',
    outDir: 'dist',
  },
})
