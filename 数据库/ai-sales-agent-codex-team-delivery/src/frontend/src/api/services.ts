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
import { analyzeCase, buildStrategies, runScenario } from '@/mocks/analyzer'
import { modelConfigSchema, modelProviderSchema, modelTestResultSchema } from './schemas'
import { apiClient, ApiError, USE_MOCK } from './client'
import { riskAgent } from './riskAgent'
import {
  canSubmitDemoVisit,
  fetchSavedAnalysis,
  fetchSavedOpportunities,
  fetchSavedVisits,
  isDatabaseCase,
  isSavedCase,
  savedCasesEnabled,
} from './savedVisits'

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

export const caseService = {
  async list(): Promise<CaseSummary[]> {
    const custom = customCaseSummaries().filter((item) => !isSavedCase(item.caseId))
    const stored = savedCasesEnabled ? await fetchSavedOpportunities() : []
    const official = USE_MOCK
      ? MOCK_DATASET.summaries
      : (await riskAgent.listCases()).map(withUiMeta)
    const entries = new Map([...official, ...custom].map((item) => [item.caseId, item]))
    for (const row of stored) {
      entries.set(
        row.caseId,
        row.isCustom
          ? row
          : withUiMeta({
              ...row,
              displayName: row.displayName === row.caseId ? undefined : row.displayName,
              customer: row.customer || undefined,
            }),
      )
    }
    return [...entries.values()]
  },

  async features(caseId: string): Promise<FeatureRecord[]> {
    if (savedCasesEnabled && /^case_\d+$/.test(caseId) && !isDatabaseCase(caseId)) {
      await fetchSavedOpportunities()
    }
    if (isDatabaseCase(caseId)) return fetchSavedVisits(caseId)
    const custom = getCustomCase(caseId)
    if (custom) return clone(custom.features)
    if (canSubmitDemoVisit(caseId)) {
      const seed = MOCK_DATASET.featuresByCase[caseId] ?? []
      const stored = await fetchSavedVisits(caseId)
      const bySeq = new Map([...seed, ...stored].map((visit) => [visit.seq, visit]))
      return [...bySeq.values()].sort((left, right) => left.seq - right.seq)
    }
    if (USE_MOCK) {
      const records = MOCK_DATASET.featuresByCase[caseId]
      if (!records) throw new ApiError('CASE_NOT_FOUND', `案例 ${caseId} 不存在`)
      return clone(records)
    }
    return riskAgent.listFeatures(caseId)
  },
}

export const analysisService = {
  async getCached(caseId: string): Promise<AnalysisBundle | null> {
    if (USE_MOCK || isCustomCase(caseId) || isDatabaseCase(caseId)) return null
    return riskAgent.getCachedBundle(caseId)
  },

  async run(caseId: string, features: FeatureRecord[]): Promise<AnalysisBundle> {
    if (isDatabaseCase(caseId)) {
      const results: NonNullable<Awaited<ReturnType<typeof fetchSavedAnalysis>>>[] = []
      for (let start = 0; start < features.length; start += 6) {
        const batch = await Promise.all(
          features.slice(start, start + 6).map(({ seq }) => fetchSavedAnalysis(caseId, seq)),
        )
        for (const item of batch) if (item !== null) results.push(item)
      }
      const source = results.at(-1)?.report.outcome.source
      return {
        caseId,
        risks: results.map(({ snapshot }) => snapshot),
        outcomes: results.map(({ report }) => report.outcome),
        savedReports: Object.fromEntries(
          results.map(({ snapshot, report }) => [snapshot.seq, report]),
        ),
        meta: {
          modelName: '已保存的分析',
          modelVersion: '',
          promptVersion: '',
          generatedAt: '',
          mode: source === 'hybrid_llm' ? 'hybrid' : source === 'llm_only' ? 'llm' : 'rule',
        },
      }
    }
    if (USE_MOCK || isCustomCase(caseId)) return analyzeCase(caseId, features)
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

export const evalService = {
  async summary(): Promise<unknown | null> {
    if (USE_MOCK) return null
    const { data } = await apiClient.get('/api/evals/summary')
    return data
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
