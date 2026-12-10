import type { ModelConfig, ModelProvider, ModelProviderId } from '@/types/domain'

/**
 * 国内常用模型 Provider 注册表。
 * 模型名称与接入点可能随厂商调整，界面允许手动输入；后端返回的列表优先。
 */
export const MODEL_PROVIDERS: ModelProvider[] = [
  {
    id: 'deepseek',
    name: 'DeepSeek',
    description: 'OpenAI-compatible，性价比高，适合批量分析',
    baseUrl: 'https://api.deepseek.com',
    compatible: 'openai',
    models: ['deepseek-chat', 'deepseek-reasoner'],
    requiresKey: true,
    docsUrl: 'https://api-docs.deepseek.com',
  },
  {
    id: 'qwen',
    name: '通义千问',
    description: '阿里云百炼 DashScope 兼容模式',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    compatible: 'openai',
    models: ['qwen-plus', 'qwen-max', 'qwen-turbo'],
    requiresKey: true,
    docsUrl: 'https://help.aliyun.com/zh/model-studio/',
  },
  {
    id: 'zhipu',
    name: '智谱 GLM',
    description: 'GLM 系列，OpenAI-compatible',
    baseUrl: 'https://open.bigmodel.cn/api/paas/v4',
    compatible: 'openai',
    models: ['glm-4-plus', 'glm-4-air', 'glm-4-flash'],
    requiresKey: true,
    docsUrl: 'https://open.bigmodel.cn/dev/api',
  },
  {
    id: 'moonshot',
    name: 'Moonshot Kimi',
    description: '长上下文，OpenAI-compatible',
    baseUrl: 'https://api.moonshot.cn/v1',
    compatible: 'openai',
    models: ['moonshot-v1-8k', 'moonshot-v1-32k', 'moonshot-v1-128k'],
    requiresKey: true,
    docsUrl: 'https://platform.moonshot.cn/docs',
  },
  {
    id: 'doubao',
    name: '火山方舟豆包',
    description: '火山引擎 Ark 接入点，模型 ID 以控制台为准',
    baseUrl: 'https://ark.cn-beijing.volces.com/api/v3',
    compatible: 'openai',
    models: ['doubao-pro-32k', 'doubao-lite-32k'],
    requiresKey: true,
    docsUrl: 'https://www.volcengine.com/docs/82379',
  },
  {
    id: 'baichuan',
    name: '百川智能',
    description: 'Baichuan 系列，OpenAI-compatible',
    baseUrl: 'https://api.baichuan-ai.com/v1',
    compatible: 'openai',
    models: ['Baichuan4', 'Baichuan3-Turbo'],
    requiresKey: true,
    docsUrl: 'https://platform.baichuan-ai.com/docs',
  },
  {
    id: 'minimax',
    name: 'MiniMax',
    description: 'abab 系列，OpenAI-compatible',
    baseUrl: 'https://api.minimax.chat/v1',
    compatible: 'openai',
    models: ['abab6.5s-chat', 'abab6.5g-chat'],
    requiresKey: true,
    docsUrl: 'https://platform.minimaxi.com/document',
  },
  {
    id: 'openai-compatible',
    name: '自定义兼容接口',
    description: '私有网关、Ollama、vLLM 或其他 OpenAI-compatible 服务',
    baseUrl: '',
    compatible: 'openai',
    models: [],
    requiresKey: true,
  },
]

export const DEFAULT_MODEL_CONFIG: ModelConfig = {
  provider: 'deepseek',
  model: 'deepseek-chat',
  baseUrl: MODEL_PROVIDERS[0]!.baseUrl,
  temperature: 0.2,
  maxTokens: 4096,
  useServerKey: false,
}

export function getProvider(id: ModelProviderId): ModelProvider {
  return MODEL_PROVIDERS.find((item) => item.id === id) ?? MODEL_PROVIDERS[0]!
}
