import { spawn } from 'node:child_process'
import { existsSync, mkdirSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const tempRoot = path.join(root, 'var', 'test-tmp')
mkdirSync(tempRoot, { recursive: true })
const bundled = path.join(process.env.USERPROFILE || '', '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe')
const candidates = [process.env.COGAME_PYTHON, bundled, 'python'].filter(Boolean)
const python = candidates.find(candidate => candidate === 'python' || existsSync(candidate))
if (!python) throw new Error('未找到 Python。请设置 COGAME_PYTHON。')
const child = spawn(python, ['-B', '-m', 'unittest', 'discover', '-v', '-p', 'test_*.py'], {
  cwd: root,
  stdio: 'inherit',
  env: { ...process.env, TEMP: tempRoot, TMP: tempRoot, TMPDIR: tempRoot },
})
child.on('exit', code => process.exit(code ?? 1))
