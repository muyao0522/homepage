import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { modelService } from '@/api/services'
import { useModelStore } from '@/stores/model'
import type { ModelConfig } from '@/types/domain'

const baseConfig: ModelConfig = {
  provider: 'deepseek',
  model: 'deepseek-chat',
  baseUrl: 'https://api.deepseek.com',
  temperature: 0.2,
  maxTokens: 4096,
  useServerKey: false,
}

beforeEach(() => {
  setActivePinia(createPinia())
  sessionStorage.clear()
})

describe('model service', () => {
  it('注册表包含常用国内厂商与自定义接口', async () => {
    const providers = await modelService.providers()
    const ids = providers.map((item) => item.id)
    expect(ids).toContain('deepseek')
    expect(ids).toContain('qwen')
    expect(ids).toContain('zhipu')
    expect(ids).toContain('moonshot')
    expect(ids).toContain('doubao')
    expect(ids).toContain('openai-compatible')
  })

  it('使用服务端 Key 时连接测试成功', async () => {
    const result = await modelService.test({ ...baseConfig, useServerKey: true })
    expect(result.ok).toBe(true)
  })

  it('未提供 Key 时返回鉴权错误', async () => {
    const result = await modelService.test(baseConfig)
    expect(result.ok).toBe(false)
    expect(result.code).toBe('MODEL_AUTH_FAILED')
  })

  it('自定义接口缺少 Base URL 时返回参数错误', async () => {
    const result = await modelService.test({
      ...baseConfig,
      provider: 'openai-compatible',
      baseUrl: '',
      useServerKey: true,
    })
    expect(result.ok).toBe(false)
    expect(result.code).toBe('MODEL_BAD_REQUEST')
  })

  it('提供 Key 时连接测试成功', async () => {
    const result = await modelService.test(baseConfig, 'sk-test-123456')
    expect(result.ok).toBe(true)
  })
})

describe('model store', () => {
  it('会话 Key 不进入 active 配置，清除后回到未配置', () => {
    const store = useModelStore()
    store.setSessionKey('sk-test-123456')
    expect(store.configured).toBe(true)
    expect(JSON.stringify(store.active)).not.toContain('sk-test-123456')
    store.clearKey()
    expect(store.configured).toBe(false)
  })

  it('切换厂商会同步默认模型与 Base URL', () => {
    const store = useModelStore()
    store.setProvider('qwen')
    expect(store.active.provider).toBe('qwen')
    expect(store.active.model).toBe('qwen-plus')
    expect(store.active.baseUrl).toContain('dashscope')
  })
})
