import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ command }) => {
  if (command === 'build' && process.env.VERCEL === '1') {
    if (process.env.VITE_API_BASE_URL !== '/api') {
      throw new Error('Set VITE_API_BASE_URL=/api for the Vercel same-origin proxy.')
    }
  }
  return { plugins: [react(), tailwindcss()] }
})
