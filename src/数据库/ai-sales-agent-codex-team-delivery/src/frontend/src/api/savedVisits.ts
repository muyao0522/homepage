import { z } from 'zod'
import { shallowRef } from 'vue'
import type { CaseSummary, FeatureRecord, SavedReport } from '@/types/domain'
import { RISK_KEYS } from '@/types/domain'
import { agentBOutcomeSchema } from './agentBSchemas'
import { featureRecordSchema, riskSnapshotSchema } from './schemas'

const historySchema = z.object({
  snapshot: riskSnapshotSchema,
  report: z.object({
    outcome: agentBOutcomeSchema,
    primary_risk: z.object({ category: z.enum(RISK_KEYS) }),
    strategies: z.array(
      z.object({
        strategy_id: z.string(),
        title: z.string(),
        what_first: z.string(),
        action_1_2w: z.string(),
        preconditions: z.string(),
        expected_gain: z.string(),
        cost: z.string(),
        new_risks: z.string(),
        validation_signal: z.string(),
        stop_loss: z.string(),
      }),
    ),
  }),
})

export async function fetchSavedAnalysis(caseId: string, seq: number) {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/analysis?seq=${seq}`)
  const body = await response.json()
  if (response.status === 404 && body?.error?.code === 'ANALYSIS_NOT_FOUND') return null
  if (!response.ok || body?.ok !== true) throw new Error('历史分析加载失败')
  const data = historySchema.parse(body.data)
  if (
    data.snapshot.case_id !== caseId ||
    data.snapshot.seq !== seq ||
    data.report.outcome.case_id !== caseId ||
    data.report.outcome.seq !== seq
  )
    throw new Error('历史分析与当前跟进不匹配')
  const report: SavedReport = data.report
  return { snapshot: data.snapshot, report }
}

export function canSubmitDemoVisit(caseId: string): boolean {
  return Boolean(
    caseId &&
    import.meta.env.VITE_HISTORY_API_TARGET &&
    caseId === import.meta.env.VITE_VISIT_DEMO_CASE,
  )
}

export const savedCasesEnabled = Boolean(
  import.meta.env.VITE_HISTORY_API_TARGET && import.meta.env.VITE_SAVED_CASES_ENABLED === 'true',
)

const databaseCaseIds = shallowRef(new Set<string>())

export function isDatabaseCase(caseId: string): boolean {
  return isSavedCase(caseId) || databaseCaseIds.value.has(caseId)
}

export function isSavedCase(caseId: string): boolean {
  return savedCasesEnabled && caseId.startsWith('custom_db_')
}

async function requestSavedData(path: string, options?: RequestInit): Promise<unknown> {
  const response = await fetch(path, options)
  const body = await response.json().catch(() => null)
  if (!response.ok || body?.ok !== true) {
    const message = body?.error?.message
    throw new Error(typeof message === 'string' ? message : '跟进服务暂不可用')
  }
  return body.data
}

export async function fetchSavedVisits(caseId: string): Promise<FeatureRecord[]> {
  const path = `/api/cases/${encodeURIComponent(caseId)}/visits`
  const visits = z.array(featureRecordSchema).parse(await requestSavedData(path))
  if (visits.some((visit) => visit.case_id !== caseId)) throw new Error('跟进商机编号不匹配')
  return visits
}

export async function submitSavedVisit(visit: FeatureRecord): Promise<void> {
  const path = `/api/cases/${encodeURIComponent(visit.case_id)}/visits`
  const response = await requestSavedData(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(visit),
  })
  const { snapshot } = z
    .object({
      snapshot: z.object({ case_id: z.string(), seq: z.number().int() }),
    })
    .parse(response)
  if (snapshot.case_id !== visit.case_id || snapshot.seq !== visit.seq) {
    throw new Error('分析结果与提交的跟进编号不匹配')
  }
}

const savedOpportunitySchema = z.object({
  case_id: z.string(),
  display_name: z.string(),
  customer: z.string(),
  seq_count: z.number().int().positive(),
  first_date: z.string(),
  last_date: z.string(),
  latest_stage: z.string(),
})

export async function fetchSavedOpportunities(): Promise<CaseSummary[]> {
  const rows = z.array(savedOpportunitySchema).parse(await requestSavedData('/api/opportunities'))
  databaseCaseIds.value = new Set(rows.map((row) => row.case_id))
  return rows.map((row) => ({
    caseId: row.case_id,
    displayName: row.display_name,
    customer: row.customer,
    split: isSavedCase(row.case_id)
      ? 'custom'
      : ['case_06', 'case_08'].includes(row.case_id)
        ? 'test'
        : 'train',
    isCustom: isSavedCase(row.case_id),
    hasLabels: false,
    seqCount: row.seq_count,
    firstDate: row.first_date,
    lastDate: row.last_date,
    latestStage: row.latest_stage,
  }))
}

export async function createSavedOpportunity(
  displayName: string,
  customer: string,
  firstVisit: FeatureRecord,
): Promise<void> {
  const response = await requestSavedData('/api/opportunities', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name: displayName, customer, first_visit: firstVisit }),
  })
  const created = z
    .object({ case_id: z.string(), analysis_status: z.enum(['pending', 'complete']) })
    .parse(response)
  if (created.case_id !== firstVisit.case_id) throw new Error('保存后返回的商机编号不匹配')
}

export async function retrySavedOpportunityAnalysis(caseId: string, seq: number): Promise<void> {
  const response = await requestSavedData(
    `/api/opportunities/${encodeURIComponent(caseId)}/analysis?seq=${seq}`,
    { method: 'POST' },
  )
  const { snapshot } = z
    .object({
      snapshot: z.object({ case_id: z.string(), seq: z.number().int() }),
    })
    .parse(response)
  if (snapshot.case_id !== caseId || snapshot.seq !== seq) {
    throw new Error('返回的分析与这次拜访不匹配')
  }
}
