import react from '@vitejs/plugin-react'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, type Plugin } from 'vite'

const rootDir = path.dirname(fileURLToPath(import.meta.url))
const moduleRoot = path.resolve(rootDir, '..')
const appDataPath = path.resolve(moduleRoot, 'out/app-data.json')
const refreshScript = path.resolve(moduleRoot, 'refresh.sh')
const skillFs = path.resolve(moduleRoot, 'skill_fs.py')

function json(res: import('http').ServerResponse, code: number, payload: unknown) {
  const body = JSON.stringify(payload)
  res.statusCode = code
  res.setHeader('Content-Type', 'application/json; charset=utf-8')
  res.setHeader('Cache-Control', 'no-store')
  res.end(body)
}

function runSkillFs(args: string[]): unknown {
  const proc = spawnSync('python3', [skillFs, ...args], {
    cwd: moduleRoot,
    encoding: 'utf8',
  })
  try {
    return JSON.parse(proc.stdout || '{}')
  } catch {
    return { ok: false, error: proc.stderr || 'skill_fs failed' }
  }
}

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
      server.middlewares.use('/api/refresh', (req, res) => {
        if (req.method !== 'POST') {
          json(res, 405, { ok: false, error: 'POST only' })
          return
        }
        const proc = spawnSync('bash', [refreshScript, '--force'], {
          cwd: moduleRoot,
          encoding: 'utf8',
          timeout: 180_000,
        })
        let created: string | undefined
        if (fs.existsSync(appDataPath)) {
          try {
            created = JSON.parse(fs.readFileSync(appDataPath, 'utf8')).created_at
          } catch {
            created = undefined
          }
        }
        const ok = proc.status === 0
        json(res, ok ? 200 : 500, {
          ok,
          returncode: proc.status,
          stdout: (proc.stdout || '').slice(-2000),
          stderr: (proc.stderr || '').slice(-2000),
          created_at: created,
        })
      })
      server.middlewares.use('/api/skill-tree', (req, res) => {
        const u = new URL(req.url || '', 'http://127.0.0.1')
        const dir = u.searchParams.get('dir') || ''
        const payload = runSkillFs(['tree', dir]) as { ok?: boolean }
        json(res, payload.ok ? 200 : 403, payload)
      })
      server.middlewares.use('/api/skill-file', (req, res) => {
        const u = new URL(req.url || '', 'http://127.0.0.1')
        const dir = u.searchParams.get('dir') || ''
        const filePath = u.searchParams.get('path') || ''
        const payload = runSkillFs(['file', dir, filePath]) as { ok?: boolean }
        json(res, payload.ok ? 200 : 400, payload)
      })
      server.middlewares.use('/api/skill-diff', (req, res) => {
        const u = new URL(req.url || '', 'http://127.0.0.1')
        const left = u.searchParams.get('left') || ''
        const right = u.searchParams.get('right') || ''
        const filePath = u.searchParams.get('path') || 'SKILL.md'
        const payload = runSkillFs(['diff', left, right, filePath]) as { ok?: boolean }
        json(res, payload.ok ? 200 : 400, payload)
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
