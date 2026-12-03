import { ref } from 'vue'
import { defineStore } from 'pinia'
import type { RiskSnapshot, ScenarioPatch, ScenarioResult } from '@/types/domain'
import { scenarioService } from '@/api/services'

export const useScenarioStore = defineStore('scenario', () => {
  const patch = ref<ScenarioPatch>({})
  const result = ref<ScenarioResult | null>(null)
  const running = ref(false)
  const error = ref('')

  function setPatch(next: ScenarioPatch): void {
    patch.value = { ...next }
  }

  async function run(caseId: string, snapshot: RiskSnapshot): Promise<ScenarioResult | null> {
    running.value = true
    error.value = ''
    try {
      const next = await scenarioService.run(caseId, snapshot.seq, patch.value, snapshot)
      result.value = next
      return next
    } catch (err) {
      error.value = err instanceof Error ? err.message : '复测失败'
      return null
    } finally {
      running.value = false
    }
  }

  function reset(): void {
    patch.value = {}
    result.value = null
    error.value = ''
  }

  return { patch, result, running, error, setPatch, run, reset }
})
