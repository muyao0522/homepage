import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import type { AnalysisBundle, FeatureRecord, OutcomePrediction, RiskSnapshot } from '@/types/domain'
import { analysisService } from '@/api/services'

export const useAnalysisStore = defineStore('analysis', () => {
  const bundle = ref<AnalysisBundle | null>(null)
  const status = ref<'idle' | 'loading' | 'success' | 'error'>('idle')
  const error = ref('')

  const riskBySeq = computed(() => {
    const map = new Map<number, RiskSnapshot>()
    for (const item of bundle.value?.risks ?? []) map.set(item.seq, item)
    return map
  })

  const outcomeBySeq = computed(() => {
    const map = new Map<number, OutcomePrediction>()
    for (const item of bundle.value?.outcomes ?? []) map.set(item.seq, item)
    return map
  })

  function reset(): void {
    bundle.value = null
    status.value = 'idle'
    error.value = ''
  }

  async function run(caseId: string, features: FeatureRecord[]): Promise<void> {
    status.value = 'loading'
    error.value = ''
    try {
      bundle.value = await analysisService.run(caseId, features)
      status.value = 'success'
    } catch (err) {
      error.value = err instanceof Error ? err.message : '分析失败'
      status.value = 'error'
    }
  }

  async function load(caseId: string, features: FeatureRecord[]): Promise<void> {
    status.value = 'loading'
    error.value = ''
    try {
      const cached = await analysisService.getCached(caseId)
      bundle.value = cached ?? (await analysisService.run(caseId, features))
      status.value = 'success'
    } catch (err) {
      error.value = err instanceof Error ? err.message : '分析失败'
      status.value = 'error'
    }
  }

  function getSnapshot(seq: number): RiskSnapshot | undefined {
    return riskBySeq.value.get(seq)
  }

  function getOutcome(seq: number): OutcomePrediction | undefined {
    return outcomeBySeq.value.get(seq)
  }

  return {
    bundle,
    status,
    error,
    riskBySeq,
    outcomeBySeq,
    reset,
    run,
    load,
    getSnapshot,
    getOutcome,
  }
})
