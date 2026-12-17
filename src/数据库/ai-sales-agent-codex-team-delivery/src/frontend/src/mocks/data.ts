import type { CaseSummary, FeatureRecord } from '@/types/domain'
import { parseFeatureLines } from '@/api/schemas'
import { CASE_UI_META } from './uiMeta'

const TRAIN_CASES = ['case_01', 'case_02', 'case_03', 'case_04', 'case_05', 'case_09']
const TEST_CASES = ['case_06', 'case_08']

const rawModules = import.meta.glob('./features/*.jsonl', {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

export const CASE_SPLIT: Record<string, 'train' | 'test'> = Object.fromEntries([
  ...TRAIN_CASES.map((id) => [id, 'train'] as const),
  ...TEST_CASES.map((id) => [id, 'test'] as const),
])

function caseIdFromPath(path: string): string {
  const file = path.split('/').pop() ?? path
  return file.replace(/\.jsonl$/, '')
}

export function loadMockDataset(): {
  summaries: CaseSummary[]
  featuresByCase: Record<string, FeatureRecord[]>
} {
  const featuresByCase: Record<string, FeatureRecord[]> = {}

  for (const [path, raw] of Object.entries(rawModules)) {
    const caseId = caseIdFromPath(path)
    const records = parseFeatureLines(raw).sort((a, b) => a.seq - b.seq)
    featuresByCase[caseId] = records
  }

  const summaries: CaseSummary[] = Object.entries(featuresByCase)
    .map(([caseId, records]) => {
      const first = records[0]
      const last = records[records.length - 1]
      const meta = CASE_UI_META[caseId]
      return {
        caseId,
        split: CASE_SPLIT[caseId] ?? 'test',
        seqCount: records.length,
        firstDate: first?.date ?? '—',
        lastDate: last?.date ?? '—',
        latestStage: last?.stage_after ?? '需求确认',
        hasLabels: (CASE_SPLIT[caseId] ?? 'test') === 'train',
        displayName: meta?.displayName,
        customer: meta?.customer,
        demoMeta: Boolean(meta),
      }
    })
    .sort((a, b) => a.caseId.localeCompare(b.caseId))

  return { summaries, featuresByCase }
}

export const MOCK_DATASET = loadMockDataset()
