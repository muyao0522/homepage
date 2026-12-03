import { z } from 'zod'
import type { CaseSummary, FeatureRecord, OutcomePrediction, RiskSnapshot } from '@/types/domain'
import type { ChatMessage, ChatSession } from '@/types/chat'
import {
  caseSummarySchema,
  featureRecordSchema,
  outcomePredictionSchema,
  riskSnapshotSchema,
} from './schemas'
import { apiClient } from './client'

const USE_CHAT_BACKEND = import.meta.env.VITE_USE_CHAT_BACKEND === 'true'

export interface ChatSessionPayload {
  session: ChatSession
  messages: ChatMessage[]
}

export const chatBackend = {
  enabled: USE_CHAT_BACKEND,

  async health(): Promise<{ ok: boolean; service: string }> {
    const { data } = await apiClient.get('/api/chat/health')
    return data as { ok: boolean; service: string }
  },

  async listSessions(): Promise<ChatSession[]> {
    const { data } = await apiClient.get<{ sessions: ChatSession[] }>('/api/chat/sessions')
    return data.sessions
  },

  async createSession(title = '新对话'): Promise<ChatSession> {
    const { data } = await apiClient.post<ChatSession>('/api/chat/sessions', { title })
    return data
  },

  async getSession(id: string): Promise<ChatSessionPayload> {
    const { data } = await apiClient.get<ChatSessionPayload>(`/api/chat/sessions/${id}`)
    return data
  },

  async updateSession(
    id: string,
    patch: { title?: string; caseId?: string; pinned?: boolean },
  ): Promise<ChatSession> {
    const { data } = await apiClient.patch<ChatSession>(`/api/chat/sessions/${id}`, patch)
    return data
  },

  async deleteSession(id: string): Promise<void> {
    await apiClient.delete(`/api/chat/sessions/${id}`)
  },

  async clearMessages(id: string): Promise<void> {
    await apiClient.delete(`/api/chat/sessions/${id}/messages`)
  },

  async sendMessage(
    id: string,
    text: string,
    clientMessageId: string,
  ): Promise<ChatSessionPayload> {
    const { data } = await apiClient.post<ChatSessionPayload>(`/api/chat/sessions/${id}/messages`, {
      text,
      clientMessageId,
    })
    return data
  },

  async listCases(): Promise<CaseSummary[]> {
    const { data } = await apiClient.get<{ cases: unknown }>('/api/chat/cases')
    return z.array(caseSummarySchema).parse(data.cases)
  },

  async features(caseId: string): Promise<FeatureRecord[]> {
    const { data } = await apiClient.get<{ features: unknown }>(
      `/api/chat/cases/${caseId}/features`,
    )
    return z.array(featureRecordSchema).parse(data.features)
  },

  /** 对话后端落库的 Agent A 风险快照（详情页用它，而不是前端本地分析）。 */
  async snapshots(caseId: string): Promise<RiskSnapshot[]> {
    const { data } = await apiClient.get<{ snapshots: unknown }>(
      `/api/chat/cases/${encodeURIComponent(caseId)}/snapshots`,
    )
    return z.array(riskSnapshotSchema).parse(data.snapshots)
  },

  /** 对话后端落库的 Agent B 结局。 */
  async outcomes(caseId: string): Promise<OutcomePrediction[]> {
    const { data } = await apiClient.get<{ outcomes: unknown }>(
      `/api/chat/cases/${encodeURIComponent(caseId)}/outcomes`,
    )
    return z.array(outcomePredictionSchema.passthrough()).parse(data.outcomes)
  },
}
