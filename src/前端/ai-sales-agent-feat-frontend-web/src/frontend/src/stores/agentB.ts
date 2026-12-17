import { ref } from 'vue'
import { defineStore } from 'pinia'
import type { RiskSnapshot } from '@/types/domain'
import type { AgentBResult, AgentBWhatIfResult } from '@/api/agentBSchemas'
import {
  agentB,
  type AgentBOptions,
  type AgentBOutcomeMode,
  type AgentBWhatIfPatch,
} from '@/api/agentB'
import { USE_MOCK } from '@/api/client'
import { isCustomCase } from '@/mocks/customCases'
import { isDbCase } from '@/api/opportunities'

type AgentBStatus = 'idle' | 'loading' | 'success' | 'error'

function cacheKey(caseId: string, seq: number, options: AgentBOptions = {}): string {
  return [caseId, seq, options.use_llm ? 'llm' : 'rule', options.outcome_mode ?? 'rule'].join('::')
}

function whatIfKey(
  caseId: string,
  seq: number,
  patch: AgentBWhatIfPatch,
  includeOutcome: boolean,
  options: Pick<AgentBOptions, 'outcome_mode'> = {},
): string {
  return [
    caseId,
    seq,
    JSON.stringify(patch),
    includeOutcome ? 'outcome' : 'risk-only',
    options.outcome_mode ?? 'rule',
  ].join('::')
}

export const useAgentBStore = defineStore('agentB', () => {
  const result = ref<AgentBResult | null>(null)
  const status = ref<AgentBStatus>('idle')
  const error = ref('')
  const cache = new Map<string, AgentBResult>()

  const whatIf = ref<AgentBWhatIfResult | null>(null)
  const whatIfStatus = ref<AgentBStatus>('idle')
  const whatIfError = ref('')
  const whatIfCache = new Map<string, AgentBWhatIfResult>()

  const useLlm = ref(false)
  const outcomeMode = ref<AgentBOutcomeMode>('rule')

  function setUseLlm(value: boolean): void {
    useLlm.value = value
  }

  function setOutcomeMode(value: AgentBOutcomeMode): void {
    outcomeMode.value = value
  }

  function getCached(
    caseId: string,
    seq: number,
    options: AgentBOptions = {},
  ): AgentBResult | null {
    return cache.get(cacheKey(caseId, seq, options)) ?? null
  }

  function clearActive(): void {
    result.value = null
    status.value = 'idle'
    error.value = ''
  }

  function reset(): void {
    cache.clear()
    whatIfCache.clear()
    clearActive()
    clearWhatIf()
  }

  /**
   * 当前快照调用 Agent B。Mock 模式与自定义商机不请求后端，页面继续用本地推演。
   */
  async function load(
    caseId: string,
    snapshot: RiskSnapshot,
    options: AgentBOptions = {},
    force = false,
  ): Promise<AgentBResult | null> {
    if (USE_MOCK || (isCustomCase(caseId) && !isDbCase(caseId))) {
      clearActive()
      return null
    }

    const resolved: AgentBOptions = {
      use_llm: options.use_llm ?? useLlm.value,
      outcome_mode: options.outcome_mode ?? outcomeMode.value,
    }

    if (!force) {
      const cached = getCached(caseId, snapshot.seq, resolved)
      if (cached) {
        result.value = cached
        status.value = 'success'
        error.value = ''
        return cached
      }
    }

    status.value = 'loading'
    error.value = ''
    result.value = null
    try {
      const data = await agentB.generate(snapshot, resolved)
      cache.set(cacheKey(caseId, snapshot.seq, resolved), data)
      result.value = data
      status.value = 'success'
      return data
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Agent B 生成失败'
      status.value = 'error'
      return null
    }
  }

  function clearWhatIf(): void {
    whatIf.value = null
    whatIfStatus.value = 'idle'
    whatIfError.value = ''
  }

  async function runWhatIf(
    caseId: string,
    snapshot: RiskSnapshot,
    patch: AgentBWhatIfPatch,
    includeOutcome = false,
    options: Pick<AgentBOptions, 'outcome_mode'> = {},
    force = false,
  ): Promise<AgentBWhatIfResult | null> {
    if (USE_MOCK || (isCustomCase(caseId) && !isDbCase(caseId))) {
      clearWhatIf()
      return null
    }

    const resolvedMode = options.outcome_mode ?? outcomeMode.value
    const key = whatIfKey(caseId, snapshot.seq, patch, includeOutcome, {
      outcome_mode: resolvedMode,
    })
    if (!force) {
      const cached = whatIfCache.get(key)
      if (cached) {
        whatIf.value = cached
        whatIfStatus.value = 'success'
        whatIfError.value = ''
        return cached
      }
    }

    whatIfStatus.value = 'loading'
    whatIfError.value = ''
    whatIf.value = null
    try {
      const data = await agentB.whatIf(snapshot, patch, includeOutcome, {
        outcome_mode: resolvedMode,
      })
      whatIfCache.set(key, data)
      whatIf.value = data
      whatIfStatus.value = 'success'
      return data
    } catch (err) {
      whatIfError.value = err instanceof Error ? err.message : 'Agent B 复测失败'
      whatIfStatus.value = 'error'
      return null
    }
  }

  return {
    result,
    status,
    error,
    whatIf,
    whatIfStatus,
    whatIfError,
    useLlm,
    outcomeMode,
    setUseLlm,
    setOutcomeMode,
    load,
    runWhatIf,
    getCached,
    clearActive,
    clearWhatIf,
    reset,
  }
})
