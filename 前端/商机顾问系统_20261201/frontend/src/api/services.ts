import { z } from 'zod'
import type {
  AnalysisBundle,
  CaseSummary,
  FeatureRecord,
  ModelConfig,
  ModelProvider,
  ModelTestResult,
  OutcomePrediction,
  RiskKey,
  RiskSnapshot,
  ScenarioPatch,
  ScenarioResult,
  Strategy,
  StrategyBundle,
} from '@/types/domain'
import { MODEL_PROVIDERS } from '@/config/modelProviders'
import { MOCK_DATASET } from '@/mocks/data'
import { CASE_UI_META } from '@/mocks/uiMeta'
import { analyzeCase, buildStrategies, predictOutcome, runScenario } from '@/mocks/analyzer'
import { modelConfigSchema, modelProviderSchema, modelTestResultSchema } from './schemas'
import { apiClient, ApiError, USE_MOCK } from './client'
import { riskAgent } from './riskAgent'
import { chatBackend } from './chatBackend'
import { historyApi, type DbOpportunity, type DbStrategy } from './historyApi'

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

function isChatCase(caseId: string): boolean {
  return caseId.startsWith('custom_db_')
}

async function loadChatCases(): Promise<CaseSummary[]> {
  if (!chatBackend.enabled) return []
  try {
    return await chatBackend.listCases()
  } catch {
    return []
  }
}

/** 数据库行 → 前端 CaseSummary（展示名优先用 UI 元数据，其次用库里的名字） */
function fromDb(row: DbOpportunity): CaseSummary {
  const meta = CASE_UI_META[row.case_id]
  return {
    caseId: row.case_id,
    split: row.case_id.startsWith('case_') ? 'train' : 'custom',
    seqCount: row.seq_count,
    firstDate: row.first_date ?? '',
    lastDate: row.last_date ?? '',
    latestStage: (row.latest_stage ?? '需求确认') as CaseSummary['latestStage'],
    hasLabels: false,
    displayName: meta?.displayName ?? row.display_name ?? row.case_id,
    customer: meta?.customer ?? row.customer ?? undefined,
    demoMeta: Boolean(meta),
    isCustom: row.case_id.startsWith('custom_'),
  }
}

export const caseService = {
  async list(): Promise<CaseSummary[]> {
    // 数据库是基准：优先用 PostgreSQL 的商机列表
    const dbRows = await historyApi.listOpportunities().catch(() => [] as DbOpportunity[])
    if (dbRows.length) {
      const merged = dbRows.map(fromDb)
      const seen = new Set(merged.map((item) => item.caseId))
      // 对话后端里还没同步进数据库的商机，先作为补充显示
      for (const item of await loadChatCases()) {
        if (seen.has(item.caseId)) continue
        seen.add(item.caseId)
        merged.push(item)
      }
      return merged
    }
    // 数据库不可用时的兜底：对话后端 + Agent A
    const chat = await loadChatCases()
    const official = USE_MOCK ? MOCK_DATASET.summaries : (await riskAgent.listCases()).map(withUiMeta)
    const seen = new Set<string>()
    const merged: CaseSummary[] = []
    for (const item of [...chat, ...official]) {
      if (seen.has(item.caseId)) continue
      seen.add(item.caseId)
      merged.push(item)
    }
    return merged
  },

  async features(caseId: string): Promise<FeatureRecord[]> {
    // 数据库是基准：库里有这帧的拜访记录就直接用
    const db = await historyApi.bundle(caseId).catch(() => null)
    if (db?.features?.length) return db.features
    if (isChatCase(caseId) && chatBackend.enabled) {
      return chatBackend.features(caseId)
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
  async getCached(_caseId: string): Promise<AnalysisBundle | null> {
    // 统一走数据库（或兜底链路），不再使用 Agent A 的进程内缓存
    return null
  },

  async run(caseId: string, features: FeatureRecord[]): Promise<AnalysisBundle> {
    // 数据库是基准：库里有分析结果就直接用（风险快照 + 结局）
    const db = await historyApi.bundle(caseId).catch(() => null)
    if (db?.analyses?.length) {
      return {
        caseId,
        risks: db.analyses.map((item) => item.snapshot),
        outcomes: db.analyses.map((item) => item.report.outcome),
        meta: {
          modelName: '数据库分析（PostgreSQL）',
          modelVersion: 'postgres',
          promptVersion: 'n/a',
          generatedAt: new Date().toISOString(),
          mode: 'rule',
        },
      }
    }
    // 兜底：对话后端 / 本地推演
    if (isChatCase(caseId) && chatBackend.enabled) {
      const risks = await chatBackend.snapshots(caseId).catch(() => [] as RiskSnapshot[])
      if (risks.length) {
        const outcomes = await chatBackend
          .outcomes(caseId)
          .catch(() => [] as OutcomePrediction[])
        const bySeq = new Map(outcomes.map((item) => [item.seq, item]))
        return {
          caseId,
          risks,
          outcomes: risks.map((snapshot) => bySeq.get(snapshot.seq) ?? predictOutcome(snapshot)),
          meta: {
            modelName: '风险诊断 Agent',
            modelVersion: 'risk_judge_v1',
            promptVersion: 'n/a',
            generatedAt: new Date().toISOString(),
            mode: 'rule',
          },
        }
      }
    }
    if (isChatCase(caseId)) {
      return analyzeCase(caseId, features)
    }
    if (USE_MOCK) {
      return analyzeCase(caseId, features)
    }
    return riskAgent.buildBundle(caseId, features)
  },
}

export const strategyService = {
  // 数据库是基准：优先用库里 report.strategies 的两条策略，缺失时回退本地推演
  async get(
    caseId: string,
    seq: number,
    risk: RiskKey,
    snapshot: RiskSnapshot,
  ): Promise<StrategyBundle> {
    const db = await historyApi.bundle(caseId).catch(() => null)
    const analysis = db?.analyses.find((item) => item.seq === seq)
    const report = analysis?.report
    const dbStrategies = report?.strategies
    const mainRisk = (report?.primary_risk?.category as RiskKey | undefined) ?? risk
    if (Array.isArray(dbStrategies) && dbStrategies.length === 2 && risk === mainRisk) {
      return {
        caseId,
        seq,
        mainRisk,
        strategies: dbStrategies.map((item) => toDbStrategy(item, mainRisk)),
        recommended: 'A',
        pending: [],
      }
    }
    return buildStrategies(snapshot, risk)
  },
}

function splitList(value?: string): string[] {
  return (value ?? '')
    .split(/[；;\n]/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function dueInDays(text: string): number {
  if (/1\s*[–-]\s*2\s*周/.test(text)) return 14
  if (/下周|7\s*天/.test(text)) return 7
  if (/本周|3\s*天/.test(text)) return 3
  return 7
}

/** 数据库里扁平化的策略（12 个字段）→ 前端策略卡片结构 */
function toDbStrategy(item: DbStrategy, risk: RiskKey): Strategy {
  const action = item.action_1_2w ?? item.what_first ?? item.title
  return {
    id: item.strategy_id === 'B' ? 'B' : 'A',
    targetRisk: risk,
    title: item.title,
    summary: item.which_path ?? item.what_first ?? item.title,
    actions: [
      {
        owner: item.target_role ?? '',
        dueInDays: dueInDays(action),
        target: item.target_role ?? '',
        action,
        result: item.expected_gain ?? '',
      },
    ],
    conditions: splitList(item.preconditions),
    benefits: splitList(item.expected_gain),
    costs: splitList(item.cost),
    newRisks: splitList(item.new_risks),
    validationSignals: splitList(item.validation_signal),
    stopConditions: splitList(item.stop_loss),
  }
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
