import { readFile, readdir, stat } from 'node:fs/promises'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const targets = ['src', 'dist']
const ignore = new Set(['node_modules', '.git', 'tests', 'docs', 'coverage'])
const patterns = [
  /sk-[A-Za-z0-9]{16,}/g,
  /Bearer\s+[A-Za-z0-9._-]{20,}/g,
  /api[_-]?key\s*[:=]\s*["'][A-Za-z0-9._-]{16,}["']/gi,
]

async function walk(dir) {
  const entries = await readdir(dir, { withFileTypes: true })
  const files = []
  for (const entry of entries) {
    if (ignore.has(entry.name)) continue
    const full = join(dir, entry.name)
    if (entry.isDirectory()) files.push(...(await walk(full)))
    else files.push(full)
  }
  return files
}

async function exists(path) {
  try {
    await stat(path)
    return true
  } catch {
    return false
  }
}

const findings = []
for (const target of targets) {
  const dir = join(root, target)
  if (!(await exists(dir))) continue
  for (const file of await walk(dir)) {
    if (file.endsWith('.map')) continue
    const text = await readFile(file, 'utf8')
    for (const pattern of patterns) {
      pattern.lastIndex = 0
      const match = pattern.exec(text)
      if (match) {
        findings.push(`${relative(root, file)} -> ${match[0].slice(0, 12)}…`)
      }
    }
  }
}

if (findings.length) {
  console.error('发现疑似密钥，请移除后再提交：')
  for (const item of findings) console.error(`  - ${item}`)
  process.exit(1)
}

console.log('check:secrets passed: 未发现疑似 API Key / Bearer Token。')
