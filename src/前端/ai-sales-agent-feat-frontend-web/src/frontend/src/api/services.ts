import { z } from 'zod'
import type {
  AnalysisBundle,
  CaseSummary,
  FeatureRecord,
  ModelConfig,
  ModelProvider,
  ModelTestResult,
  RiskKey,
  RiskSnapshot,
  ScenarioPatch,
  ScenarioResult,
  StrategyBundle,
} from '@/types/domain'
import { MODEL_PROVIDERS } from '@/config/modelProviders'
import { MOCK_DATASET } from '@/mocks/data'
import { CASE_UI_META } from '@/mocks/uiMeta'
import { customCaseSummaries, getCustomCase, isCustomCase } from '@/mocks/customCases'
import { analyzeCase, buildStrategies, predictOutcome, runScenario } from '@/mocks/analyzer'
import { modelConfigSchema, modelProviderSchema, modelTestResultSchema } from './schemas'
import { apiClient, ApiError, USE_MOCK } from './client'
import { riskAgent } from './riskAgent'
import { isDbCase, opportunityApi, type DbAnalysis, type DbOpportunity } from './opportunities'

function withUiMeta(summary: CaseSummary): CaseSummary {
  const meta = CASE_UI_META[summary.caseId]
  if (!meta) return summary
  return {
    ...summary,
    displayName: summary.displayName ?? meta.displayName,
    customer: summary.customer ?? meta.customer,
    demoMeta: true,
  }
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function toDbSummary(item: DbOpportunity): CaseSummary {
  return {
    caseId: item.case_id,
    split: 'custom',
    seqCount: item.seq_count,
    firstDate: item.first_date,
    lastDate: item.last_date,
    latestStage: (item.latest_stage || '需求确认') as CaseSummary['latestStage'],
    hasLabels: false,
    displayName: item.display_name,
    customer: item.customer || undefined,
    isCustom: true,
  }
}

async function mapWithLimit<T, R>(
  items: T[],
  limit: number,
  fn: (item: T) => Promise<R>,
): Promise<R[]> {
  const results: R[] = new Array(items.length)
  let cursor = 0
  async function worker(): Promise<void> {
    while (cursor < items.length) {
      const index = cursor
      cursor += 1
      results[index] = await fn(items[index]!)
    }
  }
  const size = Math.max(1, Math.min(limit, items.length))
  await Promise.all(Array.from({ length: size }, () => worker()))
  return results
}

async function buildDbBundle(caseId: string, features: FeatureRecord[]): Promise<AnalysisBundle> {
  const seqs = [...features].map((item) => item.seq).sort((a, b) => a - b)
  const analyses = await mapWithLimit(seqs, 4, (seq) => opportunityApi.analysis(caseId, seq))
  const found = analyses.filter((item): item is DbAnalysis => Boolean(item))
  const risks = found.map((item) => item.snapshot)
  const outcomes = found.map((item) => item.report?.outcome ?? predictOutcome(item.snapshot))
  return {
    caseId,
    risks,
    outcomes,
    meta: {
      modelName: '风险诊断 Agent（数据库）',
      modelVersion: 'risk_core_v1',
      promptVersion: 'n/a',
      generatedAt: new Date().toISOString(),
      mode: 'hybrid',
    },
  }
}

function demoFeatures(caseId: string): FeatureRecord[] | undefined {
  const records = MOCK_DATASET.featuresByCase[caseId]
  return records ? clone(records) : undefined
}

export const caseService = {
  async list(): Promise<CaseSummary[]> {
    const custom = customCaseSummaries()
    const demo = MOCK_DATASET.summaries
    if (USE_MOCK) return [...custom, ...demo]

    const [dbCases, official] = await Promise.all([
      opportunityApi.list().catch(() => [] as DbOpportunity[]),
      riskAgent.listCases().catch(() => [] as CaseSummary[]),
    ])
    const seen = new Set(dbCases.map((item) => item.case_id))
    // custom_db_ 商机以数据库为唯一来源：Agent A 内存里可能残留已删除的案例。
    const officialCases = official
      .map(withUiMeta)
      .filter((item) => !isDbCase(item.caseId) && !seen.has(item.caseId))
    for (const item of officialCases) seen.add(item.caseId)
    const demoCases = demo.filter((item) => !seen.has(item.caseId))
    return [...dbCases.map(toDbSummary), ...officialCases, ...demoCases]
  },

  async features(caseId: string): Promise<FeatureRecord[]> {
    if (isDbCase(caseId)) {
      const visits = await opportunityApi.visits(caseId)
      return visits.sort((a, b) => a.seq - b.seq)
    }
    const custom = getCustomCase(caseId)
    if (custom) return clone(custom.features)
    const demo = demoFeatures(caseId)
    if (demo) return demo
    if (USE_MOCK) {
      throw new ApiError('CASE_NOT_FOUND', `案例 ${caseId} 不存在`)
    }
    return riskAgent.listFeatures(caseId)
  },
}

export const analysisService = {
  async getCached(caseId: string): Promise<AnalysisBundle | null> {
    if (USE_MOCK || isCustomCase(caseId) || isDbCase(caseId) || demoFeatures(caseId)) {
      return null
    }
    return riskAgent.getCachedBundle(caseId)
  },

  async run(caseId: string, features: FeatureRecord[]): Promise<AnalysisBundle> {
    if (isDbCase(caseId)) return buildDbBundle(caseId, features)
    if (USE_MOCK || isCustomCase(caseId) || demoFeatures(caseId)) {
      return analyzeCase(caseId, features)
    }
    return riskAgent.buildBundle(caseId, features)
  },
}

export const strategyService = {
  // 后端策略接口尚未提供，先基于（可来自真实后端的）风险快照做本地推演。
  async get(
    _caseId: string,
    _seq: number,
    risk: RiskKey,
    snapshot: RiskSnapshot,
  ): Promise<StrategyBundle> {
    return buildStrategies(snapshot, risk)
  },
}

export const scenarioService = {
  // 后端复测接口尚未提供，先基于当前风险快照做本地推演。
  async run(
    _caseId: string,
    _seq: number,
    patch: ScenarioPatch,
    snapshot: RiskSnapshot,
  ): Promise<ScenarioResult> {
    return runScenario(snapshot, patch)
  },
}

function mockLatency(model: string): number {
  return 120 + ((model.length * 37) % 380)
}

function mockTestResult(config: ModelConfig, apiKey?: string): ModelTestResult {
  const model = config.model.trim()
  const latencyMs = mockLatency(model || 'model')
  if (!model) {
    return { ok: false, code: 'MODEL_BAD_REQUEST', message: '请填写模型名称', model, latencyMs: 0 }
  }
  if (config.provider === 'openai-compatible' && !config.baseUrl?.trim()) {
    return {
      ok: false,
      code: 'MODEL_BAD_REQUEST',
      message: '自定义兼容接口必须填写 Base URL',
      model,
      latencyMs: 0,
    }
  }
  if (config.useServerKey) {
    return { ok: true, message: '已使用服务端 Key（Mock 模式）', model, latencyMs }
  }
  const key = apiKey?.trim() ?? ''
  if (!key) {
    return { ok: false, code: 'MODEL_AUTH_FAILED', message: '未提供 API Key', model, latencyMs: 0 }
  }
  if (key.length < 8) {
    return {
      ok: false,
      code: 'MODEL_AUTH_FAILED',
      message: 'API Key 长度过短，请检查是否粘贴完整',
      model,
      latencyMs,
    }
  }
  if (/timeout/i.test(key)) {
    return {
      ok: false,
      code: 'MODEL_TIMEOUT',
      message: '模拟连接超时，请稍后重试',
      model,
      latencyMs,
    }
  }
  if (/rate/i.test(key)) {
    return {
      ok: false,
      code: 'MODEL_RATE_LIMITED',
      message: '模拟触发限流，请稍后重试或切换模型',
      model,
      latencyMs,
    }
  }
  return { ok: true, message: '连接成功（Mock 模式，不会真实调用模型）', model, latencyMs }
}

export const modelService = {
  async providers(): Promise<ModelProvider[]> {
    if (USE_MOCK) return MODEL_PROVIDERS
    const { data } = await apiClient.get('/api/models/providers')
    return z.array(modelProviderSchema).parse(data)
  },

  async active(): Promise<ModelConfig | null> {
    if (USE_MOCK) return null
    try {
      const { data } = await apiClient.get('/api/models/active')
      return modelConfigSchema.parse(data)
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null
      throw error
    }
  },

  async test(config: ModelConfig, apiKey?: string): Promise<ModelTestResult> {
    if (USE_MOCK) return mockTestResult(config, apiKey)
    const { data } = await apiClient.post('/api/models/test', { ...config, apiKey })
    return modelTestResultSchema.parse(data)
  },

  async save(config: ModelConfig, apiKey?: string): Promise<ModelConfig> {
    if (USE_MOCK) return config
    const { data } = await apiClient.put('/api/models/active', { ...config, apiKey })
    return modelConfigSchema.parse(data)
  },
}
