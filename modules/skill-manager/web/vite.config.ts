import react from '@vitejs/plugin-react'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, type Plugin } from 'vite'

const rootDir = path.dirname(fileURLToPath(import.meta.url))
const appDataPath = path.resolve(rootDir, '../out/app-data.json')

function appDataApi(): Plugin {
  return {
    name: 'skill-manager-app-data',
    configureServer(server) {
      server.middlewares.use('/api/data', (_req, res) => {
        if (!fs.existsSync(appDataPath)) {
          res.statusCode = 503
          res.setHeader('Content-Type', 'text/plain; charset=utf-8')
          res.end('app-data.json missing — run bash regenerate.sh from modules/skill-manager')
          return
        }
        res.setHeader('Content-Type', 'application/json; charset=utf-8')
        res.setHeader('Cache-Control', 'no-store')
        fs.createReadStream(appDataPath).pipe(res)
      })
    },
  }
}

export default defineConfig({
  plugins: [react(), appDataApi()],
  server: {
    host: '127.0.0.1',
    port: 8801,
    strictPort: true,
  },
  preview: {
    host: '127.0.0.1',
    port: 8801,
    strictPort: true,
  },
})
