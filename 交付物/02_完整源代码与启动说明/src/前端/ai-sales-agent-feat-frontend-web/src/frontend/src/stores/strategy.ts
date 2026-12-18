import { ref } from 'vue'
import { defineStore } from 'pinia'
import type { RiskKey, RiskSnapshot, StrategyBundle } from '@/types/domain'
import { strategyService } from '@/api/services'

function cacheKey(caseId: string, seq: number, risk: RiskKey): string {
  return `${caseId}:${seq}:${risk}`
}

export const useStrategyStore = defineStore('strategy', () => {
  const cache = ref<Record<string, StrategyBundle>>({})
  const loading = ref(false)
  const error = ref('')

  async function load(
    caseId: string,
    snapshot: RiskSnapshot,
    risk: RiskKey,
  ): Promise<StrategyBundle | null> {
    const key = cacheKey(caseId, snapshot.seq, risk)
    const cached = cache.value[key]
    if (cached) return cached
    loading.value = true
    error.value = ''
    try {
      const bundle = await strategyService.get(caseId, snapshot.seq, risk, snapshot)
      cache.value = { ...cache.value, [key]: bundle }
      return bundle
    } catch (err) {
      error.value = err instanceof Error ? err.message : '策略生成失败'
      return null
    } finally {
      loading.value = false
    }
  }

  function get(caseId: string, seq: number, risk: RiskKey): StrategyBundle | undefined {
    return cache.value[cacheKey(caseId, seq, risk)]
  }

  function clear(): void {
    cache.value = {}
    error.value = ''
  }

  return { cache, loading, error, load, get, clear }
})
