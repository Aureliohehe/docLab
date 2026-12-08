import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'
import { viteStaticCopy } from 'vite-plugin-static-copy'

const proxy = {
  '/api': { target: process.env.DOCLAB_API_URL || 'http://127.0.0.1:8000', changeOrigin: false },
}

export default defineConfig({
  plugins: [vue(), tailwindcss(), viteStaticCopy({
    targets: ['cmaps', 'standard_fonts', 'wasm', 'iccs', 'LICENSE'].map((name) => ({
      src: `node_modules/pdfjs-dist/${name}`,
      dest: 'pdfjs',
      rename: { stripBase: 2 },
    })),
  })],
  server: { proxy, cors: false },
  preview: { proxy, cors: false },
})
