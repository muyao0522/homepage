import { readFile, readdir, stat } from 'node:fs/promises'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const targets = ['src', 'dist']
const ignore = new Set(['node_modules', '.git', 'tests', 'docs', 'coverage', '_local'])
const patterns = [
  /risk_labels/g,
  /outcome_labels/g,
  /final_outcome/g,
  /first_risk_seq/g,
  /days_to_outcome/g,
  /submission_template/g,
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
      if (pattern.test(text)) {
        findings.push(`${relative(root, file)} -> ${pattern.source}`)
      }
    }
  }
}

if (findings.length) {
  console.error('发现疑似训练标签/金标引用，请移除后再提交：')
  for (const item of findings) console.error(`  - ${item}`)
  process.exit(1)
}

console.log('check:no-gold passed: 未发现训练标签或冻结答案引用。')
