import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { AxiosError } from 'axios'
import { analyzeCase } from '@/mocks/analyzer'
import { MOCK_DATASET } from '@/mocks/data'
import { MODEL_PROVIDERS } from '@/config/modelProviders'
import {
  RISK_KEYS,
  type AnalysisBundle,
  type FeatureRecord,
  type RiskEntry,
  type RiskKey,
  type RiskLevel,
  type RiskSnapshot,
  type RiskStatus,
} from '@/types/domain'

const BASE_DELAY = 120
const LLM_DELAY = 1200

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function jsonResponse<T>(
  config: InternalAxiosRequestConfig,
  data: T,
  status = 200,
): AxiosResponse<T> {
  return {
    data,
    status,
    statusText: status >= 200 && status < 300 ? 'OK' : 'ERROR',
    headers: {},
    config,
  }
}

function fail(
  config: InternalAxiosRequestConfig,
  status: number,
  code: string,
  message: string,
): never {
  const response = jsonResponse(config, { error: { code, message } }, status)
  throw new AxiosError(message, String(status), config, null, response)
}

function parseBody(data: unknown): Record<string, unknown> {
  if (!data) return {}
  if (typeof data === 'string') {
    try {
      return JSON.parse(data) as Record<string, unknown>
    } catch {
      return {}
    }
  }
  if (typeof data === 'object') return data as Record<string, unknown>
  return {}
}

/** 仅契约替身使用的失败开关，供 E2E 模拟错误路径。 */
function readFailureFlag(): string | null {
  if (typeof localStorage === 'undefined') return null
  return localStorage.getItem('sg_contract_fail')
}

function featuresFor(caseId: string): FeatureRecord[] | null {
  return MOCK_DATASET.featuresByCase[caseId] ?? null
}

const bundleCache = new Map<string, AnalysisBundle>()

function bundleFor(caseId: string): AnalysisBundle | null {
  const cached = bundleCache.get(caseId)
  if (cached) return cached
  const features = featuresFor(caseId)
  if (!features?.length) return null
  const bundle = analyzeCase(caseId, features)
  bundleCache.set(caseId, bundle)
  return bundle
}

function toText(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map((item) => String(item)).join('、')
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${key}：${String(item)}`)
      .join('；')
  }
  return String(value)
}

function valueType(value: unknown): string {
  if (value === null) return 'null'
  if (Array.isArray(value)) return 'list'
  if (value && typeof value === 'object') return 'dict'
  return 'str'
}

function toBackendFrame(feature: FeatureRecord) {
  return {
    case_id: feature.case_id,
    seq: feature.seq,
    after_visit: feature.after_visit,
    date: feature.date,
    stage_after: feature.stage_after,
    no_change: feature.changes.length === 0,
    changes: feature.changes.map((change, index) => ({
      idx: index + 1,
      field: change.field,
      label: change.label,
      old: change.old,
      old_text: toText(change.old),
      new: change.new,
      new_text: toText(change.new),
      new_type: valueType(change.new),
      quote: change.evidence,
    })),
  }
}

function casesResponse() {
  return {
    api_version: 'api_v1',
    cases: MOCK_DATASET.summaries.map((summary) => {
      const features = featuresFor(summary.caseId) ?? []
      const stages = [...new Set(features.map((feature) => feature.stage_after))]
      return {
        case_id: summary.caseId,
        frames: summary.seqCount,
        date_start: summary.firstDate,
        date_end: summary.lastDate,
        stages,
        latest_seq: features[features.length - 1]?.seq ?? summary.seqCount,
        risk_summary: {},
      }
    }),
  }
}

function snapshotResponse(caseId: string, seqParam: unknown) {
  const bundle = bundleFor(caseId)
  if (!bundle) return null
  const last = bundle.risks[bundle.risks.length - 1]
  const seq = Number(seqParam) || last?.seq
  const snapshot = bundle.risks.find((item) => item.seq === seq)
  if (!snapshot) return null
  return {
    api_version: 'api_v1',
    ...snapshot,
    meta: {
      rule_version: 'contract_mock',
      judged: true,
      judge_source: 'contract_mock',
      validation_errors: [],
    },
  }
}

function evidenceResponse(caseId: string, params: Record<string, unknown>) {
  const features = featuresFor(caseId)
  if (!features) return null
  const lastSeq = features[features.length - 1]?.seq ?? 0
  const upto = Number(params.upto_seq) || lastSeq
  const group = typeof params.group === 'string' ? params.group : undefined
  const q = typeof params.q === 'string' ? params.q : undefined
  const items: { seq: number; field: string; quote: string }[] = []
  for (const feature of features) {
    if (feature.seq > upto) continue
    for (const change of feature.changes) {
      if (group && !(change.field === group || change.field.startsWith(`${group}.`))) continue
      if (q && !change.evidence.includes(q)) continue
      items.push({ seq: feature.seq, field: change.field, quote: change.evidence })
    }
  }
  return { api_version: 'api_v1', case_id: caseId, upto_seq: upto, count: items.length, items }
}

function risksResponse(caseId: string, params: Record<string, unknown>) {
  const bundle = bundleFor(caseId)
  if (!bundle) return null
  const type = (typeof params.type === 'string' ? params.type : 'budget') as RiskKey
  if (!RISK_KEYS.includes(type)) return null
  const lastSeq = bundle.risks[bundle.risks.length - 1]?.seq ?? 0
  const upto = Number(params.upto_seq) || lastSeq
  const prefix = bundle.risks.filter((item) => item.seq <= upto)
  const timeline = prefix.map((item) => ({
    seq: item.seq,
    status: item.risks[type].status,
    level: item.risks[type].level,
  }))
  const onset = bundle.risks.find((item) => item.risks[type].status === 'present')?.seq ?? null
  const current = prefix[prefix.length - 1]
  return {
    api_version: 'api_v1',
    case_id: caseId,
    risk_type: type,
    onset_seq: onset,
    current_status: current?.risks[type].status ?? 'uncertain',
    timeline,
  }
}

const PRESET_RISK: Record<
  string,
  { key: RiskKey; status: RiskStatus; level: RiskLevel; claim: string }
> = {
  budget_approved: { key: 'budget', status: 'absent', level: 'low', claim: '契约替身：预算已获批' },
  budget_frozen: {
    key: 'budget',
    status: 'present',
    level: 'critical',
    claim: '契约替身：预算被冻结',
  },
  decision_maker_met: {
    key: 'decision_chain',
    status: 'absent',
    level: 'low',
    claim: '契约替身：已见决策人',
  },
  decision_path_blocked: {
    key: 'decision_chain',
    status: 'present',
    level: 'critical',
    claim: '契约替身：决策路径受阻',
  },
  competitor_exit: {
    key: 'competition',
    status: 'absent',
    level: 'low',
    claim: '契约替身：竞品退出',
  },
  competitor_poc_started: {
    key: 'competition',
    status: 'present',
    level: 'high',
    claim: '契约替身：竞品开始试点',
  },
  deadline_extended: {
    key: 'timeline',
    status: 'absent',
    level: 'low',
    claim: '契约替身：时间节点延后',
  },
  champion_transferred: {
    key: 'relationship',
    status: 'present',
    level: 'high',
    claim: '契约替身：关键推动人变动',
  },
}

function applyPatch(snapshot: RiskSnapshot, patch: unknown): RiskSnapshot {
  const after = clone(snapshot)
  if (typeof patch === 'string') {
    const preset = PRESET_RISK[patch]
    if (preset) {
      after.risks[preset.key] = {
        ...after.risks[preset.key],
        status: preset.status,
        level: preset.level,
        claim: preset.claim,
        gaps: [],
      }
    }
    return after
  }
  if (patch && typeof patch === 'object' && 'changes' in patch) {
    const changes = (patch as { changes?: Record<string, unknown> }).changes ?? {}
    for (const [key, value] of Object.entries(changes)) {
      if (!RISK_KEYS.includes(key as RiskKey)) continue
      if (!value || typeof value !== 'object') continue
      const target = key as RiskKey
      after.risks[target] = { ...after.risks[target], ...(value as Partial<RiskEntry>) }
    }
  }
  return after
}

interface AgentBSample {
  contract_version: string
  case_id: string
  seq: number
  snapshot: unknown
  outcome: Record<string, unknown> | null
  strategy: Record<string, unknown> | null
  validation: Record<string, unknown>
  meta: Record<string, unknown>
}

let samplePromise: Promise<AgentBSample> | null = null

function loadSample(): Promise<AgentBSample> {
  if (!samplePromise) {
    samplePromise = import('@/mocks/agentB/agent_b_result_sample.json').then((module) => {
      const value = (module as { default?: unknown }).default ?? module
      return value as unknown as AgentBSample
    })
  }
  return samplePromise
}

async function generateResponse(body: Record<string, unknown>) {
  const snapshot = body.snapshot as RiskSnapshot
  const options = body.options as { use_llm?: boolean } | undefined
  const sample = clone(await loadSample())
  sample.case_id = snapshot.case_id
  sample.seq = snapshot.seq
  sample.snapshot = snapshot
  if (sample.outcome) {
    sample.outcome.case_id = snapshot.case_id
    sample.outcome.seq = snapshot.seq
  }
  if (sample.strategy) {
    sample.strategy.case_id = snapshot.case_id
    sample.strategy.seq = snapshot.seq
  }
  const llm = sample.meta.strategy_llm
  if (options?.use_llm && llm && typeof llm === 'object') {
    ;(llm as Record<string, unknown>).requested = true
    ;(llm as Record<string, unknown>).used = true
  }
  return sample
}

async function whatIfResponse(body: Record<string, unknown>) {
  const snapshot = body.snapshot as RiskSnapshot
  const patch = body.patch
  const includeOutcome = body.include_outcome === true
  const after = applyPatch(snapshot, patch)
  const sample = clone(await loadSample())
  const strategy = sample.strategy
  if (strategy) {
    strategy.case_id = snapshot.case_id
    strategy.seq = snapshot.seq
  }
  const data: Record<string, unknown> = {
    preset: typeof patch === 'string' ? patch : 'custom',
    before: snapshot,
    after,
    diff: { summary: '契约替身：模拟风险条件变化' },
    response: { strategy },
  }
  if (includeOutcome && sample.outcome) {
    const before = clone(sample.outcome)
    const afterOutcome = clone(sample.outcome)
    before.case_id = snapshot.case_id
    before.seq = snapshot.seq
    afterOutcome.case_id = snapshot.case_id
    afterOutcome.seq = snapshot.seq
    const prob = typeof afterOutcome.prob_win === 'number' ? afterOutcome.prob_win : 0.4
    afterOutcome.prob_win = Math.min(0.95, prob + 0.1)
    data.outcomes = { before, after: afterOutcome }
  }
  return data
}

export const contractMockAdapter: AxiosAdapter = async (config) => {
  const method = (config.method ?? 'get').toLowerCase()
  const url = new URL(config.url ?? '', 'http://contract-mock.local')
  const params: Record<string, unknown> = { ...(config.params as Record<string, unknown>) }
  for (const [key, value] of url.searchParams.entries()) {
    if (params[key] === undefined) params[key] = value
  }
  const path = url.pathname
  const body = parseBody(config.data)
  const options = body.options as { use_llm?: boolean } | undefined

  await sleep(options?.use_llm ? LLM_DELAY : BASE_DELAY)

  if (method === 'get' && path === '/api/health') {
    return jsonResponse(config, {
      api_version: 'api_v1',
      status: 'ok',
      rule_version: 'contract_mock',
      frozen_consistent: true,
      cases_loaded: MOCK_DATASET.summaries.length,
    })
  }

  if (method === 'get' && path === '/api/cases') {
    return jsonResponse(config, casesResponse())
  }

  if (method === 'get' && path === '/api/models/providers') {
    return jsonResponse(config, MODEL_PROVIDERS)
  }

  if (method === 'post' && path === '/api/models/test') {
    const model = typeof body.model === 'string' ? body.model : 'mock-model'
    return jsonResponse(config, {
      ok: true,
      message: '契约替身：连接成功（模拟）',
      model,
      latencyMs: BASE_DELAY,
    })
  }

  if (method === 'put' && path === '/api/models/active') {
    const { apiKey: _apiKey, ...rest } = body
    void _apiKey
    return jsonResponse(config, rest)
  }

  if (method === 'get' && path === '/api/agent-b/health') {
    return jsonResponse(config, {
      ok: true,
      service: 'agent-b',
      contract_version: 'agent_b_result_v1',
    })
  }

  if (method === 'post' && path === '/api/agent-b/generate') {
    if (!body.snapshot) return fail(config, 422, 'INVALID_SNAPSHOT', 'snapshot 不能为空')
    const failure = readFailureFlag()
    if (failure === 'agent_b') {
      return fail(config, 503, 'JUDGE_UNAVAILABLE', '判定内核不可用（契约替身模拟）')
    }
    const data = await generateResponse(body)
    if (failure === 'outcome_only') {
      return jsonResponse(config, {
        ok: true,
        data: {
          ...data,
          outcome: null,
          validation: {
            ...data.validation,
            outcome_ok: false,
            outcome_error: '契约替身：结局生成失败',
          },
        },
      })
    }
    return jsonResponse(config, { ok: true, data })
  }

  if (method === 'post' && path === '/api/agent-b/what-if') {
    if (!body.snapshot) return fail(config, 422, 'INVALID_SNAPSHOT', 'snapshot 不能为空')
    if (body.patch === undefined) return fail(config, 422, 'INVALID_PATCH', 'patch 不能为空')
    if (readFailureFlag() === 'what_if') {
      return fail(config, 504, 'LLM_TIMEOUT', '复测超时（契约替身模拟）')
    }
    return jsonResponse(config, { ok: true, data: await whatIfResponse(body) })
  }

  const match = path.match(/^\/api\/cases\/([^/]+)\/(frames|snapshots|evidence|risks|export)$/)
  if (match) {
    const caseId = decodeURIComponent(match[1])
    const resource = match[2]
    if (!featuresFor(caseId)) {
      return fail(config, 404, 'CASE_NOT_FOUND', `案例 ${caseId} 不存在`)
    }
    if (resource === 'frames' && method === 'get') {
      const features = featuresFor(caseId) ?? []
      return jsonResponse(config, {
        api_version: 'api_v1',
        frames: features.map(toBackendFrame),
      })
    }
    if (resource === 'snapshots' && method === 'get') {
      const data = snapshotResponse(caseId, params.seq)
      if (!data) return fail(config, 400, 'SEQ_OUT_OF_RANGE', 'seq 超出范围')
      return jsonResponse(config, data)
    }
    if (resource === 'evidence' && method === 'get') {
      const data = evidenceResponse(caseId, params)
      if (!data) return fail(config, 400, 'MISSING_UPPER_BOUND', '缺少 upto_seq')
      return jsonResponse(config, data)
    }
    if (resource === 'risks' && method === 'get') {
      const data = risksResponse(caseId, params)
      if (!data) return fail(config, 400, 'INVALID_RISK_TYPE', '风险类型不合法')
      return jsonResponse(config, data)
    }
    if (resource === 'export' && method === 'get') {
      const bundle = bundleFor(caseId)
      if (!bundle) return fail(config, 404, 'CASE_NOT_FOUND', `案例 ${caseId} 不存在`)
      const text = `${bundle.risks.map((item) => JSON.stringify(item)).join('\n')}\n`
      return {
        data: text,
        status: 200,
        statusText: 'OK',
        headers: { 'content-type': 'application/x-ndjson' },
        config,
      }
    }
  }

  return fail(config, 404, 'NOT_FOUND', `契约替身未实现：${method.toUpperCase()} ${path}`)
}
