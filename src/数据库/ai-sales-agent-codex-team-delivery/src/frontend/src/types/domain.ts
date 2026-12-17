export type KnownStage = '需求确认' | '方案探讨' | '价值验证' | '商务合同'
export type StageName = KnownStage | (string & {})

export const STAGES: KnownStage[] = ['需求确认', '方案探讨', '价值验证', '商务合同']

export type RiskKey = 'budget' | 'decision_chain' | 'competition' | 'timeline' | 'relationship'

export const RISK_KEYS: RiskKey[] = [
  'budget',
  'decision_chain',
  'competition',
  'timeline',
  'relationship',
]

export const RISK_LABELS: Record<RiskKey, string> = {
  budget: '预算',
  decision_chain: '决策链',
  competition: '竞争',
  timeline: '时间进度',
  relationship: '客户关系',
}

export const RISK_QUESTIONS: Record<RiskKey, string> = {
  budget: '钱从哪出、谁批、批到哪一步？',
  decision_chain: '能拍板的人见了吗？评审/采购走到哪？',
  competition: '客户在同需求下还有别的选择吗？',
  timeline: '客户要的时点，条件来得及吗？',
  relationship: '关键人还在推吗？信任够不够？',
}

export type RiskStatus = 'present' | 'uncertain' | 'absent'
export type RiskLevel = 'low' | 'medium' | 'high' | 'critical'
export type OutcomeLabel = '赢单' | '丢单' | '停滞' | '暂停' | '延期'

export const OUTCOME_LABELS: OutcomeLabel[] = ['赢单', '丢单', '停滞', '暂停', '延期']

export const OUTCOME_COLORS: Record<OutcomeLabel, string> = {
  赢单: 'var(--outcome-win)',
  丢单: 'var(--outcome-lose)',
  停滞: 'var(--outcome-stall)',
  暂停: 'var(--outcome-pause)',
  延期: 'var(--outcome-delay)',
}

export type ChangeValue = string | string[] | Record<string, string> | null

export interface ChangeEvent {
  field: string
  label: string
  old: ChangeValue
  new: ChangeValue
  evidence: string
}

export interface Cadence {
  days_since_last_change: number
  days_since_first: number
  changes_count: number
}

export interface FeatureRecord {
  case_id: string
  seq: number
  after_visit: number
  date: string
  stage_before: StageName
  stage_after: StageName
  stage_changed: boolean
  changes: ChangeEvent[]
  new_facts: string[]
  cadence: Cadence
}

export interface EvidenceItem {
  seq: number
  field?: string
  quote: string
}

export interface RiskEntry {
  status: RiskStatus
  level: RiskLevel
  claim: string
  evidence: EvidenceItem[]
  gaps: string[]
  confidence?: number
}

export interface RiskSnapshot {
  case_id: string
  seq: number
  context: {
    stage: StageName
    cadence?: Cadence
  }
  risks: Record<RiskKey, RiskEntry>
  summary?: Record<string, unknown>
}

export interface OutcomePrediction {
  case_id: string
  seq: number
  pred_outcome: OutcomeLabel
  prob_win?: number
}

export const MODEL_PROVIDER_IDS = [
  'deepseek',
  'qwen',
  'zhipu',
  'moonshot',
  'doubao',
  'baichuan',
  'minimax',
  'openai-compatible',
] as const

export type ModelProviderId = (typeof MODEL_PROVIDER_IDS)[number]

export interface ModelProvider {
  id: ModelProviderId
  name: string
  description: string
  baseUrl: string
  compatible: 'openai' | 'custom'
  models: string[]
  requiresKey: boolean
  docsUrl?: string
}

export interface ModelConfig {
  provider: ModelProviderId
  model: string
  baseUrl?: string
  temperature?: number
  maxTokens?: number
  useServerKey: boolean
}

export interface ModelInfo {
  provider: ModelProviderId
  providerName: string
  model: string
  baseUrlHost: string
  temperature?: number
  maxTokens?: number
}

export interface ModelTestResult {
  ok: boolean
  code?: string
  message: string
  model: string
  latencyMs: number
}

export interface AnalysisMeta {
  modelName: string
  modelVersion: string
  promptVersion: string
  generatedAt: string
  mode: 'rule' | 'llm' | 'hybrid'
  elapsedMs?: number
  provider?: ModelProviderId
  providerName?: string
  model?: string
  baseUrlHost?: string
  temperature?: number
  maxTokens?: number
  tokens?: { prompt: number; completion: number; total: number }
  costCny?: number
}

export interface AnalysisBundle {
  caseId: string
  risks: RiskSnapshot[]
  outcomes: OutcomePrediction[]
  meta: AnalysisMeta
  savedReports?: Record<number, SavedReport>
}

export interface SavedReport {
  outcome: OutcomePrediction & { source?: string; confidence?: string; drivers?: string[] }
  primary_risk: { category: RiskKey }
  strategies: {
    strategy_id: string
    title: string
    what_first: string
    action_1_2w: string
    preconditions: string
    expected_gain: string
    cost: string
    new_risks: string
    validation_signal: string
    stop_loss: string
  }[]
}

export interface CaseSummary {
  caseId: string
  split: 'train' | 'test' | 'custom'
  seqCount: number
  firstDate: string
  lastDate: string
  latestStage: StageName
  hasLabels: boolean
  displayName?: string
  customer?: string
  demoMeta?: boolean
  isCustom?: boolean
}

export type EvidenceIntegrity = 'ok' | 'future' | 'not_found'

export interface StrategyAction {
  owner: string
  dueInDays: number
  target: string
  action: string
  result: string
}

export interface Strategy {
  id: 'A' | 'B'
  targetRisk: RiskKey
  title: string
  summary: string
  actions: StrategyAction[]
  conditions: string[]
  benefits: string[]
  costs: string[]
  newRisks: string[]
  validationSignals: string[]
  stopConditions: string[]
}

export interface StrategyBundle {
  caseId: string
  seq: number
  mainRisk: RiskKey
  strategies: Strategy[]
  recommended?: 'A' | 'B'
  pending: string[]
}

export interface ScenarioPatch {
  budgetStatus?: 'approved' | 'pending' | 'unknown' | 'rejected'
  decisionAttitude?: 'supportive' | 'neutral' | 'opposed' | 'unknown'
  competitorProgress?: 'none' | 'contacted' | 'piloting' | 'shortlisted'
  deadline?: string
  keyPersonChange?: boolean
}

export interface RiskState {
  status: RiskStatus
  level: RiskLevel
  claim: string
}

export interface ScenarioChange {
  key: RiskKey
  before: RiskState
  after: RiskState
  reason: string
}

export interface ScenarioDiff {
  changed: ScenarioChange[]
  unchanged: { key: RiskKey; state: RiskState }[]
  outcomeBefore?: OutcomeLabel
  outcomeAfter?: OutcomeLabel
  strategyChanged: boolean
  strategyNote?: string
  summary: string
}

export interface ScenarioResult {
  baseline: RiskSnapshot
  variant: RiskSnapshot
  diff: ScenarioDiff
  patch: ScenarioPatch
  strategiesAfter?: StrategyBundle
}

export interface RiskClassMetric {
  key: RiskKey
  precision: number
  recall: number
  f1: number
  tp: number
  fp: number
  fn: number
}

export interface OutcomeMetric {
  n: number
  accuracy: number
  macroF1: number
  truth?: Partial<Record<OutcomeLabel, number>>
  pred?: Partial<Record<OutcomeLabel, number>>
}

export interface EvalSummary {
  datasetVersion: string
  model: {
    provider?: ModelProviderId
    providerName?: string
    name: string
    version: string
    promptVersion: string
    temperature?: number
  }
  riskOnly: {
    perClass: RiskClassMetric[]
    macroF1?: number
  }
  outcomeOnlyGoldRisk: OutcomeMetric
  endToEnd: OutcomeMetric
  baseline?: {
    name: string
    riskMacroF1?: number
    outcomeMacroF1?: number
  }
  extra?: {
    evidenceAccuracy?: number
    leadTimeChanges?: number
    hallucinationCount?: number
  }
  cost?: {
    tokens?: number
    latencyMs?: number
  }
  cases?: {
    caseId: string
    riskMacroF1?: number
    outcomeCorrect?: boolean
    errorTypes: string[]
  }[]
  errors?: { caseId: string; seq?: number; type: string; description: string }[]
}
