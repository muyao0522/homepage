import axios, { type AxiosInstance } from 'axios'
import { contractMockAdapter } from './contractMock'

export const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

/** 契约替身：仅当关闭本地 Mock 且显式开启时生效，用于在后端缺席时验证真实适配层。 */
export const USE_CONTRACT_MOCK = import.meta.env.VITE_USE_CONTRACT_MOCK === 'true' && !USE_MOCK

export interface ApiErrorBody {
  code?: string
  message?: string
  requestId?: string
  details?: unknown
  // 风险诊断 Agent / Agent B 使用 {"error": {"code", "message", "details"}} 包裹
  error?: {
    code?: string
    message?: string
    details?: unknown
  }
  // FastAPI 的 HTTPException / 参数校验错误放在 detail 里
  detail?: unknown
}

interface ErrorDetail {
  code?: string
  message?: string
  details?: unknown
}

/** 把 FastAPI 的 detail（字符串 / {code,message} / 校验错误数组）统一成 code+message。 */
function normalizeDetail(detail: unknown): ErrorDetail {
  if (!detail) return {}
  if (typeof detail === 'string') return { message: detail }
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string; loc?: unknown[] } | undefined
    if (first && typeof first.msg === 'string') {
      const field = Array.isArray(first.loc)
        ? first.loc.filter((part) => part !== 'body' && part !== 'query').join('.')
        : ''
      return { code: 'VALIDATION_ERROR', message: field ? `${field}：${first.msg}` : first.msg }
    }
    return { code: 'VALIDATION_ERROR', message: '请求参数校验失败' }
  }
  if (typeof detail === 'object') {
    const value = detail as ErrorDetail
    return { code: value.code, message: value.message, details: value.details }
  }
  return {}
}

export class ApiError extends Error {
  readonly code: string
  readonly requestId?: string
  readonly status?: number
  readonly details?: unknown

  constructor(
    code: string,
    message: string,
    options?: { requestId?: string; status?: number; details?: unknown },
  ) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.requestId = options?.requestId
    this.status = options?.status
    this.details = options?.details
  }
}

export interface ApiClientOptions {
  baseURL?: string
  timeout?: number
  timeoutMessage?: string
}

export function createApiClient(options: ApiClientOptions = {}): AxiosInstance {
  // 不要在这里写死 Content-Type：上传 FormData 时会被强行标成 application/json，
  // 后端解析不到 multipart 边界，直接返回 422。JSON 请求由 axios 自动补头。
  const instance = axios.create({
    baseURL: options.baseURL ?? '',
    timeout: options.timeout ?? 120_000,
  })

  if (USE_CONTRACT_MOCK) {
    instance.defaults.adapter = contractMockAdapter
  }

  instance.interceptors.response.use(
    (response) => response,
    (error: unknown) => {
      if (axios.isAxiosError(error)) {
        if (error.code === 'ECONNABORTED') {
          return Promise.reject(
            new ApiError('MODEL_TIMEOUT', options.timeoutMessage ?? '分析超时，请重试'),
          )
        }
        const body = error.response?.data as ApiErrorBody | undefined
        const nested = body?.error
        const detail = normalizeDetail(body?.detail)
        const code = nested?.code ?? body?.code ?? detail.code
        const message = nested?.message ?? body?.message ?? detail.message
        const details = nested?.details ?? body?.details ?? detail.details
        if (code) {
          return Promise.reject(
            new ApiError(code, message ?? '请求失败', {
              requestId: body?.requestId,
              status: error.response?.status,
              details,
            }),
          )
        }
        return Promise.reject(
          new ApiError('NETWORK_ERROR', message ?? (error.message || '网络请求失败'), {
            status: error.response?.status,
          }),
        )
      }
      return Promise.reject(new ApiError('UNKNOWN_ERROR', '未知错误'))
    },
  )

  return instance
}

export const apiClient = createApiClient({
  baseURL: import.meta.env.VITE_API_BASE_URL || '',
})
