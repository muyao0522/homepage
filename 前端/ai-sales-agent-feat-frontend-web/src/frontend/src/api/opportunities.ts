import type { FeatureRecord, OutcomePrediction, RiskSnapshot } from '@/types/domain'
import type { PlanRecord } from '@/types/chat'
import { ApiError, createApiClient } from './client'

/** 数据库接口统一走 /db-api 前缀（Vite 代理到 8790 的数据服务）。 */
const dbClient = createApiClient({
  baseURL: '/db-api',
  timeout: 180_000,
  timeoutMessage: '数据库分析超时，请稍后重试',
})

interface DbEnvelope<T> {
  ok: boolean
  data?: T
  error?: { code?: string; message?: string }
}

function unwrap<T>(payload: unknown): T {
  const body = payload as DbEnvelope<T> | undefined
  if (!body || body.ok !== true) {
    throw new ApiError(
      body?.error?.code ?? 'DB_BAD_RESPONSE',
      body?.error?.message ?? '数据库返回格式异常',
    )
  }
  return body.data as T
}

export interface DbOpportunity {
  case_id: string
  display_name: string
  customer?: string
  seq_count: number
  first_date: string
  last_date: string
  latest_stage?: string
}

export interface DbAnalysis {
  snapshot_id: number
  prediction_id: number
  strategy_id: number
  snapshot: RiskSnapshot
  report?: {
    outcome?: OutcomePrediction
    strategies?: unknown[]
    primary_risk?: unknown
    strategy_source?: string
    [key: string]: unknown
  }
}

export function isDbCase(caseId: string): boolean {
  return caseId.startsWith('custom_db_')
}

export const opportunityApi = {
  async list(): Promise<DbOpportunity[]> {
    const { data } = await dbClient.get('/opportunities')
    return unwrap<DbOpportunity[]>(data)
  },

  async create(
    displayName: string,
    customer: string,
    firstVisit: FeatureRecord,
  ): Promise<{ case_id: string; analysis_status: string }> {
    const { data } = await dbClient.post('/opportunities', {
      display_name: displayName,
      customer,
      first_visit: firstVisit,
    })
    return unwrap<{ case_id: string; analysis_status: string }>(data)
  },

  async appendVisit(caseId: string, event: FeatureRecord): Promise<DbAnalysis> {
    const { data } = await dbClient.post(`/cases/${encodeURIComponent(caseId)}/visits`, event)
    return unwrap<DbAnalysis>(data)
  },

  async visits(caseId: string): Promise<FeatureRecord[]> {
    const { data } = await dbClient.get(`/cases/${encodeURIComponent(caseId)}/visits`)
    return unwrap<FeatureRecord[]>(data)
  },

  async analysis(caseId: string, seq: number): Promise<DbAnalysis | null> {
    try {
      const { data } = await dbClient.get(`/cases/${encodeURIComponent(caseId)}/analysis`, {
        params: { seq },
      })
      return unwrap<DbAnalysis>(data)
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null
      throw error
    }
  },

  async updateOpportunity(caseId: string, displayName: string, customer: string) {
    const { data } = await dbClient.patch(`/opportunities/${encodeURIComponent(caseId)}`, {
      display_name: displayName,
      customer,
    })
    return unwrap<{ case_id: string; display_name: string; customer: string }>(data)
  },

  async deleteOpportunity(caseId: string): Promise<void> {
    const { data } = await dbClient.delete(`/opportunities/${encodeURIComponent(caseId)}`)
    unwrap<{ case_id: string; deleted: boolean }>(data)
  },

  async updateVisit(caseId: string, event: FeatureRecord) {
    const { data } = await dbClient.patch(
      `/cases/${encodeURIComponent(caseId)}/visits/${event.seq}`,
      event,
    )
    return unwrap<{ case_id: string; seq: number; analysis_status: string }>(data)
  },

  async deleteVisit(caseId: string, seq: number): Promise<void> {
    const { data } = await dbClient.delete(`/cases/${encodeURIComponent(caseId)}/visits/${seq}`)
    unwrap<{ case_id: string; deleted: boolean }>(data)
  },

  async reanalyze(caseId: string): Promise<{ case_id: string; status: string }> {
    const { data } = await dbClient.post(`/cases/${encodeURIComponent(caseId)}/reanalyze`, {})
    return unwrap<{ case_id: string; status: string }>(data)
  },

  async reanalysisStatus(
    caseId: string,
  ): Promise<{ status: string; done?: number; total?: number; error?: string }> {
    const { data } = await dbClient.get(`/cases/${encodeURIComponent(caseId)}/reanalysis`)
    return unwrap<{ status: string; done?: number; total?: number; error?: string }>(data)
  },

  /** 等待重放完成；超时返回最后一次状态，不抛错。 */
  async waitForReanalysis(
    caseId: string,
    timeoutMs = 180_000,
  ): Promise<{ status: string; done?: number; total?: number; error?: string }> {
    const deadline = Date.now() + timeoutMs
    let last = await this.reanalysisStatus(caseId)
    while (last.status === 'running' && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 2000))
      last = await this.reanalysisStatus(caseId)
    }
    return last
  },
}

/** 拜访计划：与商机/拜访一起存 PostgreSQL，由数据服务 8790 提供。 */
export const planApi = {
  async list(): Promise<PlanRecord[]> {
    const { data } = await dbClient.get('/plans')
    return unwrap<PlanRecord[]>(data)
  },

  async create(input: {
    caseId: string
    planDate: string
    purpose: string
    status: PlanRecord['status']
  }): Promise<PlanRecord> {
    const { data } = await dbClient.post('/plans', input)
    return unwrap<PlanRecord>(data)
  },

  async update(
    id: string,
    patch: Partial<Pick<PlanRecord, 'planDate' | 'purpose' | 'status'>>,
  ): Promise<PlanRecord> {
    const { data } = await dbClient.patch(`/plans/${encodeURIComponent(id)}`, patch)
    return unwrap<PlanRecord>(data)
  },

  async remove(id: string): Promise<void> {
    const { data } = await dbClient.delete(`/plans/${encodeURIComponent(id)}`)
    unwrap<{ id: string; deleted: boolean }>(data)
  },
}
