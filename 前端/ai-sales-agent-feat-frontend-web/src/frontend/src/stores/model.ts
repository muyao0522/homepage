import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import type { ModelConfig, ModelProvider, ModelTestResult } from '@/types/domain'
import { MODEL_PROVIDERS, DEFAULT_MODEL_CONFIG, getProvider } from '@/config/modelProviders'
import { modelService } from '@/api/services'

const SESSION_KEY = 'sg_model_session_key'

export const useModelStore = defineStore(
  'model',
  () => {
    const providers = ref<ModelProvider[]>(MODEL_PROVIDERS)
    const active = ref<ModelConfig>({ ...DEFAULT_MODEL_CONFIG })
    const sessionKey = ref('')
    const testing = ref(false)
    const saving = ref(false)
    const testResult = ref<ModelTestResult | null>(null)
    const error = ref('')

    const activeProvider = computed(
      () =>
        providers.value.find((item) => item.id === active.value.provider) ??
        getProvider(active.value.provider),
    )
    const configured = computed(
      () => active.value.useServerKey || sessionKey.value.trim().length > 0,
    )
    const maskedKey = computed(() => {
      const key = sessionKey.value.trim()
      if (!key) return ''
      if (key.length <= 8) return '••••••••'
      return `${key.slice(0, 4)}••••${key.slice(-4)}`
    })

    function loadSessionKey(): void {
      sessionKey.value = sessionStorage.getItem(SESSION_KEY) ?? ''
    }

    function setSessionKey(key: string): void {
      sessionKey.value = key
      if (key.trim()) sessionStorage.setItem(SESSION_KEY, key)
      else sessionStorage.removeItem(SESSION_KEY)
    }

    function clearKey(): void {
      setSessionKey('')
      testResult.value = null
    }

    function setProvider(providerId: ModelConfig['provider']): void {
      const provider =
        providers.value.find((item) => item.id === providerId) ?? getProvider(providerId)
      active.value = {
        ...active.value,
        provider: provider.id,
        baseUrl: provider.baseUrl,
        model: provider.models[0] ?? active.value.model,
      }
      testResult.value = null
    }

    function updateActive(patch: Partial<ModelConfig>): void {
      active.value = { ...active.value, ...patch }
      testResult.value = null
    }

    async function load(): Promise<void> {
      loadSessionKey()
      error.value = ''
      try {
        providers.value = await modelService.providers()
        const remote = await modelService.active()
        if (remote) active.value = remote
      } catch (err) {
        error.value = err instanceof Error ? err.message : '模型配置加载失败'
      }
    }

    async function test(config?: ModelConfig): Promise<ModelTestResult> {
      testing.value = true
      error.value = ''
      try {
        const result = await modelService.test(
          config ?? active.value,
          sessionKey.value || undefined,
        )
        testResult.value = result
        return result
      } catch (err) {
        const result: ModelTestResult = {
          ok: false,
          code: 'MODEL_TEST_FAILED',
          message: err instanceof Error ? err.message : '连接测试失败',
          model: (config ?? active.value).model,
          latencyMs: 0,
        }
        testResult.value = result
        return result
      } finally {
        testing.value = false
      }
    }

    async function save(config?: ModelConfig): Promise<boolean> {
      saving.value = true
      error.value = ''
      try {
        active.value = await modelService.save(
          config ?? active.value,
          sessionKey.value || undefined,
        )
        return true
      } catch (err) {
        error.value = err instanceof Error ? err.message : '模型配置保存失败'
        return false
      } finally {
        saving.value = false
      }
    }

    return {
      providers,
      active,
      sessionKey,
      testing,
      saving,
      testResult,
      error,
      activeProvider,
      configured,
      maskedKey,
      loadSessionKey,
      setSessionKey,
      clearKey,
      setProvider,
      updateActive,
      load,
      test,
      save,
    }
  },
  {
    persist: {
      pick: ['active'],
    },
  },
)
