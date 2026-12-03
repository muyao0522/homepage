// 数据库（PostgreSQL）历史接口客户端：/api/history/* 由 vite 代理到 8790/api/*
import type { FeatureRecord, OutcomePrediction, RiskSnapshot, StageName } from '@/types/domain'

export interface DbOpportunity {
  case_id: string
  display_name: string | null
  customer: string | null
  seq_count: number
  first_date: string | null
  last_date: string | null
  latest_stage: StageName | null
}

export interface DbStrategy {
  strategy_id: string
  title: string
  which_path?: string
  what_first?: string
  action_1_2w?: string
  target_role?: string
  expected_gain?: string
  cost?: string
  new_risks?: string
  stop_loss?: string
  preconditions?: string
  validation_signal?: string
}

export interface DbReport {
  seq: number
  outcome: OutcomePrediction
  strategies?: DbStrategy[]
  primary_risk?: { category?: string; category_zh?: string; status?: string }
  fact_guard?: { passed?: boolean; violations?: string[] }
  [key: string]: unknown
}

export interface DbAnalysis {
  seq: number
  snapshot: RiskSnapshot
  report: DbReport
}

export interface DbBundle {
  case_id: string
  features: FeatureRecord[]
  analyses: DbAnalysis[]
}

const BASE = (import.meta.env.VITE_HISTORY_API_BASE as string | undefined) || '/api/history'

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${BASE}${path}`, { headers: { Accept: 'application/json' } })
  if (!response.ok) throw new Error(`HISTORY_${response.status}`)
  const body = await response.json()
  if (!body?.ok) throw new Error(body?.error?.code ?? 'HISTORY_ERROR')
  return body.data as T
}

const bundleCache = new Map<string, Promise<DbBundle>>()

export const historyApi = {
  listOpportunities(): Promise<DbOpportunity[]> {
    return get<DbOpportunity[]>('/opportunities')
  },

  bundle(caseId: string): Promise<DbBundle> {
    let cached = bundleCache.get(caseId)
    if (!cached) {
      cached = get<DbBundle>(`/cases/${encodeURIComponent(caseId)}/bundle`).catch((error) => {
        bundleCache.delete(caseId)
        throw error
      })
      bundleCache.set(caseId, cached)
    }
    return cached
  },

  clearCache(caseId?: string): void {
    if (caseId) bundleCache.delete(caseId)
    else bundleCache.clear()
  },
}
