import dayjs from 'dayjs'
import type {
  AnalysisBundle,
  CaseSummary,
  ChangeValue,
  FeatureRecord,
  RiskKey,
  RiskSnapshot,
  StageName,
} from '@/types/domain'
import type {
  RiskAgentCase,
  RiskAgentFrame,
  RiskAgentFrameChange,
  RiskAgentHealth,
  RiskAgentRiskTimeline,
} from './schemas'
import {
  riskAgentCasesSchema,
  riskAgentEvidenceSchema,
  riskAgentFramesSchema,
  riskAgentHealthSchema,
  riskAgentRiskTimelineSchema,
  riskSnapshotSchema,
  type RiskAgentEvidence,
} from './schemas'
import { apiClient } from './client'
import { predictOutcome } from '@/mocks/analyzer'
import { CASE_SPLIT } from '@/mocks/data'

const DEFAULT_STAGE: StageName = '需求确认'
const SNAPSHOT_CONCURRENCY = 6
const bundleCache = new Map<string, AnalysisBundle>()

function diffDays(from: string, to: string): number {
  if (!from || !to) return 0
  const diff = dayjs(to).diff(dayjs(from), 'day')
  return Number.isFinite(diff) ? Math.max(0, diff) : 0
}

function toChangeValue(
  raw: ChangeValue | undefined,
  text: string | undefined,
  type?: string,
): ChangeValue {
  if (raw !== undefined) {
    if (raw === null) return null
    if (typeof raw === 'string' || Array.isArray(raw)) return raw
    return { ...raw }
  }
  const value = text ?? ''
  const trimmed = value.trim()
  if (type === 'null') return null
  if (type === 'list') {
    if (!trimmed) return []
    if (trimmed.startsWith('[')) {
      try {
        const parsed = JSON.parse(trimmed) as unknown
        if (Array.isArray(parsed)) return parsed.map((item) => String(item))
      } catch {
        // 回退到分隔符拆分
      }
    }
    return trimmed
      .split(/[、,，]/)
      .map((item) => item.trim())
      .filter(Boolean)
  }
  if (type === 'dict') {
    if (!trimmed) return {}
    if (trimmed.startsWith('{')) {
      try {
        const parsed = JSON.parse(trimmed) as unknown
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
          return Object.fromEntries(
            Object.entries(parsed as Record<string, unknown>).map(([key, item]) => [
              key,
              String(item),
            ]),
          )
        }
      } catch {
        // 回退到「键：值；键：值」解析
      }
    }
    const result: Record<string, string> = {}
    for (const part of trimmed.split(/[；;]/)) {
      const index = part.search(/[：:]/)
      if (index > 0) {
        const key = part.slice(0, index).trim()
        const item = part.slice(index + 1).trim()
        if (key) result[key] = item
      }
    }
    return Object.keys(result).length ? result : trimmed
  }
  return value
}

function adaptChange(change: RiskAgentFrameChange): FeatureRecord['changes'][number] {
  return {
    field: change.field,
    label: change.label,
    old: toChangeValue(change.old, change.old_text),
    new: toChangeValue(change.new, change.new_text, change.new_type),
    evidence: change.evidence ?? change.quote ?? '',
  }
}

export function mapCaseSummary(raw: RiskAgentCase): CaseSummary {
  const split = CASE_SPLIT[raw.case_id] ?? 'test'
  const stages = raw.stages ?? []
  return {
    caseId: raw.case_id,
    split,
    seqCount: raw.frames,
    firstDate: raw.date_start,
    lastDate: raw.date_end,
    latestStage: (stages[stages.length - 1] as StageName | undefined) ?? DEFAULT_STAGE,
    hasLabels: split === 'train',
  }
}

/**
 * 把后端 `/frames` 的扁平结构还原成前端 `FeatureRecord`。
 * - `/frames` 不返回 `stage_before` 与 `cadence`，这里用前一帧阶段与日期差补齐；
 * - `new` 优先用原始值，缺失时按 `new_type` + `new_text` 尽力还原（G2 未解决前）。
 */
export function adaptFrames(caseId: string, rawFrames: RiskAgentFrame[]): FeatureRecord[] {
  const frames = [...rawFrames].sort((a, b) => a.seq - b.seq)
  const firstDate = frames[0]?.date ?? ''
  const records: FeatureRecord[] = []
  let lastChangeDate = firstDate
  let previousStage: string | undefined

  for (const frame of frames) {
    const changes = frame.changes.map(adaptChange)
    if (changes.length) lastChangeDate = frame.date
    const stageBefore = (frame.stage_before ?? previousStage ?? frame.stage_after) as StageName
    const stageAfter = frame.stage_after as StageName
    records.push({
      case_id: frame.case_id ?? caseId,
      seq: frame.seq,
      after_visit: frame.after_visit ?? frame.seq,
      date: frame.date,
      stage_before: stageBefore,
      stage_after: stageAfter,
      stage_changed: stageBefore !== stageAfter,
      changes,
      new_facts: frame.new_facts ?? [],
      cadence: {
        days_since_last_change: diffDays(lastChangeDate, frame.date),
        days_since_first: diffDays(firstDate, frame.date),
        changes_count: changes.length,
      },
    })
    previousStage = frame.stage_after
  }

  return records
}

async function mapWithConcurrency<T, R>(
  items: T[],
  limit: number,
  task: (item: T) => Promise<R>,
): Promise<R[]> {
  const results = new Array<R>(items.length)
  let cursor = 0
  const workerCount = Math.min(Math.max(1, limit), items.length)
  async function worker(): Promise<void> {
    while (cursor < items.length) {
      const index = cursor
      cursor += 1
      results[index] = await task(items[index])
    }
  }
  await Promise.all(Array.from({ length: workerCount }, worker))
  return results
}

function casePath(caseId: string): string {
  return `/api/cases/${encodeURIComponent(caseId)}`
}

async function fetchSnapshot(caseId: string, seq: number): Promise<RiskSnapshot> {
  const { data } = await apiClient.get(`${casePath(caseId)}/snapshots`, { params: { seq } })
  return riskSnapshotSchema.parse(data)
}

async function fetchHealth(): Promise<RiskAgentHealth> {
  const { data } = await apiClient.get('/api/health')
  return riskAgentHealthSchema.parse(data)
}

async function fetchCases(): Promise<CaseSummary[]> {
  const { data } = await apiClient.get('/api/cases')
  return riskAgentCasesSchema.parse(data).cases.map(mapCaseSummary)
}

async function fetchFeatures(caseId: string): Promise<FeatureRecord[]> {
  const { data } = await apiClient.get(`${casePath(caseId)}/frames`)
  return adaptFrames(caseId, riskAgentFramesSchema.parse(data).frames)
}

async function fetchSnapshots(caseId: string, seqs: number[]): Promise<RiskSnapshot[]> {
  return mapWithConcurrency(seqs, SNAPSHOT_CONCURRENCY, (seq) => fetchSnapshot(caseId, seq))
}

async function fetchRiskTimeline(
  caseId: string,
  type: RiskKey,
  uptoSeq: number,
): Promise<RiskAgentRiskTimeline> {
  const { data } = await apiClient.get(`${casePath(caseId)}/risks`, {
    params: { type, upto_seq: uptoSeq },
  })
  return riskAgentRiskTimelineSchema.parse(data)
}

async function fetchEvidence(
  caseId: string,
  uptoSeq: number,
  group?: string,
  q?: string,
): Promise<RiskAgentEvidence> {
  const { data } = await apiClient.get(`${casePath(caseId)}/evidence`, {
    params: { upto_seq: uptoSeq, group, q },
  })
  return riskAgentEvidenceSchema.parse(data)
}

/**
 * 组装 `AnalysisBundle`：风险快照来自后端，结局预测暂由本地规则基于真实快照推导，
 * 待结局 Agent 提供接口后替换。
 */
async function buildBundle(caseId: string, features: FeatureRecord[]): Promise<AnalysisBundle> {
  const seqs = [...features].sort((a, b) => a.seq - b.seq).map((item) => item.seq)
  const risks = seqs.length ? await fetchSnapshots(caseId, seqs) : []
  const bundle: AnalysisBundle = {
    caseId,
    risks,
    outcomes: risks.map(predictOutcome),
    meta: {
      modelName: '风险诊断 Agent',
      modelVersion: 'risk_judge_v1',
      promptVersion: 'n/a',
      generatedAt: new Date().toISOString(),
      mode: 'hybrid',
    },
  }
  bundleCache.set(caseId, bundle)
  return bundle
}

function getCachedBundle(caseId: string): AnalysisBundle | null {
  return bundleCache.get(caseId) ?? null
}

function clearBundle(caseId: string): void {
  bundleCache.delete(caseId)
}

export const riskAgent = {
  health: fetchHealth,
  listCases: fetchCases,
  listFeatures: fetchFeatures,
  getSnapshot: fetchSnapshot,
  listSnapshots: fetchSnapshots,
  getRiskTimeline: fetchRiskTimeline,
  getEvidence: fetchEvidence,
  buildBundle,
  getCachedBundle,
  clearBundle,
}
