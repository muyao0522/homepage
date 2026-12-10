import type { RiskSnapshot } from '@/types/domain'
import { ApiError, createApiClient } from './client'
import {
  agentBHealthSchema,
  agentBResultSchema,
  agentBWhatIfSchema,
  type AgentBHealth,
  type AgentBResult,
  type AgentBWhatIfResult,
} from './agentBSchemas'

export type AgentBOutcomeMode = 'rule' | 'hybrid' | 'llm_only'

export interface AgentBOptions {
  use_llm?: boolean
  outcome_mode?: AgentBOutcomeMode
}

/** what-if 支持的预设名，或后端约定的自定义对象。 */
export type AgentBWhatIfPatch =
  | 'budget_approved'
  | 'budget_frozen'
  | 'decision_maker_met'
  | 'decision_path_blocked'
  | 'competitor_exit'
  | 'competitor_poc_started'
  | 'deadline_extended'
  | 'champion_transferred'
  | { name: string; changes: Record<string, unknown> }

const DEFAULT_OPTIONS: Required<AgentBOptions> = { use_llm: false, outcome_mode: 'rule' }

export const agentBClient = createApiClient({
  baseURL: import.meta.env.VITE_AGENT_B_API_BASE_URL || '',
  timeout: 65_000,
  timeoutMessage: '生成超时，请重试或改用快速模式',
})

interface AgentBEnvelope<T> {
  ok?: boolean
  data?: T
  error?: { code?: string; message?: string }
}

function unwrap<T>(payload: unknown): T {
  const body = payload as AgentBEnvelope<T> | undefined
  if (!body || body.ok !== true) {
    throw new ApiError(
      body?.error?.code ?? 'AGENT_B_BAD_RESPONSE',
      body?.error?.message ?? 'Agent B 返回格式异常',
    )
  }
  return body.data as T
}

async function generate(
  snapshot: RiskSnapshot,
  options: AgentBOptions = {},
): Promise<AgentBResult> {
  const { data } = await agentBClient.post('/api/agent-b/generate', {
    snapshot,
    options: { ...DEFAULT_OPTIONS, ...options },
  })
  return agentBResultSchema.parse(unwrap<unknown>(data))
}

async function whatIf(
  snapshot: RiskSnapshot,
  patch: AgentBWhatIfPatch,
  includeOutcome = false,
  options: Pick<AgentBOptions, 'outcome_mode'> = {},
): Promise<AgentBWhatIfResult> {
  const { data } = await agentBClient.post('/api/agent-b/what-if', {
    snapshot,
    patch,
    include_outcome: includeOutcome,
    options: { outcome_mode: options.outcome_mode ?? DEFAULT_OPTIONS.outcome_mode },
  })
  return agentBWhatIfSchema.parse(unwrap<unknown>(data))
}

async function health(): Promise<AgentBHealth> {
  const { data } = await agentBClient.get('/api/agent-b/health')
  return agentBHealthSchema.parse(data)
}

export const agentB = {
  generate,
  whatIf,
  health,
}
