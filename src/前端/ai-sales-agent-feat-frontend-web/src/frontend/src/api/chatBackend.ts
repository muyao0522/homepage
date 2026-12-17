import type { ChatMessage, ChatSession } from '@/types/chat'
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

  async uploadFile(id: string, file: File, clientMessageId: string): Promise<ChatSessionPayload> {
    const form = new FormData()
    form.append('file', file)
    form.append('clientMessageId', clientMessageId)
    const { data } = await apiClient.post<ChatSessionPayload>(
      `/api/chat/sessions/${id}/upload`,
      form,
      { timeout: 180_000 },
    )
    return data
  },
}
