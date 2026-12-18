import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { useCaseStore } from '@/stores/case'
import { chatBackend } from '@/api/chatBackend'
import { getCustomCase, saveCustomCase } from '@/mocks/customCases'
import {
  clearMessages,
  deleteSession as deleteStoredSession,
  loadMessages,
  loadSessions,
  saveMessage,
  saveSession,
} from '@/utils/chatStorage'
import {
  buildMockDraft,
  buildMockFeature,
  deriveTitle,
  MOCK_OUTCOME,
  MOCK_RISK,
} from '@/features/chat/chatMock'
import type {
  ChatDraft,
  ChatMessage,
  ChatMessageType,
  ChatRole,
  ChatSession,
  NotificationCardPayload,
} from '@/types/chat'

function newId(prefix: string): string {
  const random =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : Math.random().toString(36).slice(2)
  return `${prefix}_${random}`
}

function nowIso(): string {
  return new Date().toISOString()
}

export const useChatStore = defineStore('chat', () => {
  const caseStore = useCaseStore()
  const useBackend = chatBackend.enabled

  const sessions = ref<ChatSession[]>([])
  const messages = ref<ChatMessage[]>([])
  const activeSessionId = ref('')
  const sending = ref(false)
  const initialized = ref(false)
  const search = ref('')
  const toast = ref('')
  const failedText = ref('')

  let toastTimer: ReturnType<typeof setTimeout> | undefined
  let runToken = 0

  const activeSession = computed(() =>
    sessions.value.find((item) => item.id === activeSessionId.value),
  )

  const sortedSessions = computed(() =>
    [...sessions.value].sort((a, b) => {
      if (Boolean(a.pinned) !== Boolean(b.pinned)) return a.pinned ? -1 : 1
      return b.updatedAt.localeCompare(a.updatedAt)
    }),
  )

  const filteredSessions = computed(() => {
    const keyword = search.value.trim().toLowerCase()
    if (!keyword) return sortedSessions.value
    return sortedSessions.value.filter(
      (item) =>
        item.title.toLowerCase().includes(keyword) ||
        (item.caseId ?? '').toLowerCase().includes(keyword),
    )
  })

  async function init(): Promise<void> {
    if (initialized.value) return
    initialized.value = true
    if (useBackend) {
      try {
        sessions.value = await chatBackend.listSessions()
      } catch {
        sessions.value = []
        notify('编排后端不可用，请检查 8788 服务')
      }
      return
    }
    sessions.value = await loadSessions()
  }

  async function createSession(title = '新对话'): Promise<ChatSession> {
    if (useBackend) {
      const remote = await chatBackend.createSession(title)
      sessions.value = [remote, ...sessions.value]
      activeSessionId.value = remote.id
      messages.value = []
      return remote
    }
    const now = nowIso()
    const session: ChatSession = {
      id: newId('chat'),
      title,
      createdAt: now,
      updatedAt: now,
    }
    sessions.value = [session, ...sessions.value]
    activeSessionId.value = session.id
    messages.value = []
    await saveSession(session)
    return session
  }

  async function selectSession(id: string): Promise<void> {
    if (useBackend) {
      const data = await chatBackend.getSession(id)
      const index = sessions.value.findIndex((item) => item.id === id)
      if (index >= 0) sessions.value[index] = data.session
      activeSessionId.value = id
      messages.value = data.messages
      return
    }
    const session = sessions.value.find((item) => item.id === id)
    if (!session) return
    activeSessionId.value = id
    if (session.unread) {
      session.unread = false
      await saveSession(session)
    }
    messages.value = await loadMessages(id)
  }

  async function renameSession(id: string, title: string): Promise<void> {
    if (useBackend) {
      const updated = await chatBackend.updateSession(id, { title })
      const index = sessions.value.findIndex((item) => item.id === id)
      if (index >= 0) sessions.value[index] = updated
      return
    }
    const session = sessions.value.find((item) => item.id === id)
    if (!session) return
    session.title = title.trim() || '新对话'
    session.updatedAt = nowIso()
    await saveSession(session)
  }

  async function removeSession(id: string): Promise<void> {
    if (useBackend) {
      await chatBackend.deleteSession(id)
      sessions.value = sessions.value.filter((item) => item.id !== id)
      if (activeSessionId.value === id) {
        activeSessionId.value = ''
        messages.value = []
      }
      return
    }
    await deleteStoredSession(id)
    sessions.value = sessions.value.filter((item) => item.id !== id)
    if (activeSessionId.value === id) {
      activeSessionId.value = ''
      messages.value = []
    }
  }

  async function togglePin(id: string): Promise<void> {
    if (useBackend) {
      const session = sessions.value.find((item) => item.id === id)
      if (!session) return
      const updated = await chatBackend.updateSession(id, { pinned: !session.pinned })
      const index = sessions.value.findIndex((item) => item.id === id)
      if (index >= 0) sessions.value[index] = updated
      return
    }
    const session = sessions.value.find((item) => item.id === id)
    if (!session) return
    session.pinned = !session.pinned
    await saveSession(session)
  }

  async function ensureSession(): Promise<ChatSession> {
    const current = activeSession.value
    if (current) return current
    return createSession()
  }

  async function appendMessage(
    sessionId: string,
    role: ChatRole,
    type: ChatMessageType,
    content?: string,
    payload?: unknown,
  ): Promise<ChatMessage> {
    const message: ChatMessage = {
      id: newId('msg'),
      sessionId,
      role,
      type,
      content,
      payload,
      createdAt: nowIso(),
    }
    await saveMessage(message)
    if (sessionId === activeSessionId.value) messages.value.push(message)
    const session = sessions.value.find((item) => item.id === sessionId)
    if (session) {
      session.updatedAt = message.createdAt
      if (content) session.lastMessage = content
      if (sessionId !== activeSessionId.value) session.unread = true
      await saveSession(session)
    }
    return message
  }

  async function updateMessage(id: string, patch: Partial<ChatMessage>): Promise<void> {
    const index = messages.value.findIndex((item) => item.id === id)
    if (index < 0) return
    const updated = { ...messages.value[index], ...patch }
    messages.value[index] = updated
    await saveMessage(updated)
  }

  function wait(token: number, ms: number): Promise<boolean> {
    return new Promise((resolve) => {
      setTimeout(() => resolve(token === runToken), ms)
    })
  }

  async function finishStopped(progressId: string): Promise<void> {
    await updateMessage(progressId, {
      payload: { step: 0, total: 4, label: '已停止' },
    })
    sending.value = false
  }

  async function commitDraft(
    session: ChatSession,
    draft: ChatDraft,
  ): Promise<NotificationCardPayload | null> {
    try {
      if (draft.intent === 'new_visit' && session.caseId) {
        const record = getCustomCase(session.caseId)
        if (!record) {
          await appendMessage(session.id, 'assistant', 'error_card', undefined, {
            code: 'READ_ONLY_CASE',
            message: '官方案例只读，不能通过对话追加拜访；请新建商机或使用手动录入。',
          })
          return null
        }
        const features = [...record.features].sort((a, b) => a.seq - b.seq)
        const last = features[features.length - 1]
        const seq = (last?.seq ?? 0) + 1
        const afterVisit = (last?.after_visit ?? 0) + 1
        const feature = buildMockFeature(
          record.caseId,
          seq,
          afterVisit,
          draft,
          last?.stage_after ?? '需求确认',
        )
        saveCustomCase({ ...record, features: [...features, feature] })
        await caseStore.loadCases(true)
        return {
          action: 'appended_visit',
          caseId: record.caseId,
          displayName: record.displayName,
          visitNo: afterVisit,
          seq,
          detailUrl: `/opportunities/${record.caseId}/risks?at=${seq}`,
        }
      }

      const caseId = `custom_chat_${Date.now().toString(36)}`
      const feature = buildMockFeature(caseId, 1, 1, draft, '需求确认')
      saveCustomCase({
        caseId,
        displayName: draft.displayName,
        customer: draft.customer,
        features: [feature],
        createdAt: nowIso(),
      })
      await caseStore.loadCases(true)
      session.caseId = caseId
      session.title = draft.displayName
      await saveSession(session)
      return {
        action: 'created_opportunity',
        caseId,
        displayName: draft.displayName,
        seq: 1,
        detailUrl: `/opportunities/${caseId}/risks?at=1`,
      }
    } catch (err) {
      await appendMessage(session.id, 'assistant', 'error_card', undefined, {
        code: 'COMMIT_FAILED',
        message: err instanceof Error ? err.message : '写入失败，请稍后重试',
      })
      return null
    }
  }

  async function runMockPipeline(session: ChatSession, text: string): Promise<void> {
    const token = ++runToken
    sending.value = true
    const progress = await appendMessage(session.id, 'assistant', 'assistant_progress', undefined, {
      step: 0,
      total: 4,
      label: '正在识别意图',
    })

    if (!(await wait(token, 260))) return finishStopped(progress.id)
    await updateMessage(progress.id, {
      payload: { step: 1, total: 4, label: '正在识别意图' },
    })

    if (!(await wait(token, 320))) return finishStopped(progress.id)
    await updateMessage(progress.id, {
      payload: { step: 2, total: 4, label: '正在抽取字段' },
    })

    const lastFeature = session.caseId
      ? [...(getCustomCase(session.caseId)?.features ?? [])].sort((a, b) => a.seq - b.seq).pop()
      : undefined
    const draft = buildMockDraft(
      text,
      Boolean(session.caseId),
      lastFeature?.stage_after ?? '需求确认',
    )
    await appendMessage(session.id, 'assistant', 'extraction_card', undefined, {
      ...draft,
      mock: true,
    })

    if (draft.missing.length) {
      await appendMessage(session.id, 'assistant', 'clarification_card', undefined, {
        questions: draft.missing,
      })
      sending.value = false
      return
    }

    const committed = await commitDraft(session, draft)
    if (!committed) {
      sending.value = false
      return
    }

    await updateMessage(progress.id, {
      payload: { step: 3, total: 4, label: '正在做风险分析' },
    })
    if (!(await wait(token, 420))) return finishStopped(progress.id)
    await appendMessage(session.id, 'assistant', 'risk_card', undefined, {
      ...MOCK_RISK,
      mock: true,
    })

    await updateMessage(progress.id, {
      payload: { step: 4, total: 4, label: '正在预测结局' },
    })
    if (!(await wait(token, 420))) return finishStopped(progress.id)
    await appendMessage(session.id, 'assistant', 'outcome_card', undefined, {
      ...MOCK_OUTCOME,
      mock: true,
    })
    await appendMessage(session.id, 'assistant', 'notification_card', undefined, {
      ...committed,
      mock: true,
    })

    notify(
      committed.action === 'created_opportunity'
        ? `已创建商机「${committed.displayName}」`
        : `已为「${committed.displayName}」追加第 ${committed.visitNo ?? 0} 次拜访`,
    )
    sending.value = false
  }

  async function sendMessage(text: string): Promise<string> {
    const clean = text.trim()
    if (!clean || sending.value) return activeSessionId.value

    if (useBackend) {
      sending.value = true
      failedText.value = ''
      const startedAt = Date.now()
      const beforeIds = new Set(messages.value.map((item) => item.id))
      const optimisticId = newId('temp')
      const typingId = newId('typing')
      let session: ChatSession | null = null
      let previous: { lastMessage?: string; updatedAt: string } | null = null
      try {
        session = await ensureSession()
        previous = { lastMessage: session.lastMessage, updatedAt: session.updatedAt }
        const now = nowIso()
        const optimistic: ChatMessage = {
          id: optimisticId,
          sessionId: session.id,
          role: 'user',
          type: 'user_text',
          content: clean,
          createdAt: now,
        }
        const typing: ChatMessage = {
          id: typingId,
          sessionId: session.id,
          role: 'assistant',
          type: 'assistant_typing',
          content: '正在理解你的消息，请稍候…',
          createdAt: now,
        }
        messages.value.push(optimistic, typing)
        session.lastMessage = clean
        session.updatedAt = now
        const data = await chatBackend.sendMessage(session.id, clean, newId('client'))
        const index = sessions.value.findIndex((item) => item.id === data.session.id)
        if (index >= 0) sessions.value[index] = data.session
        else sessions.value.unshift(data.session)
        if (activeSessionId.value === data.session.id) {
          messages.value = data.messages
        } else {
          // 用户等待期间切到了别的会话，不把他拽回来，只标记未读。
          const current = sessions.value.find((item) => item.id === data.session.id)
          if (current) current.unread = true
        }
        await caseStore.loadCases(true)
        const fresh = data.messages.filter(
          (item) =>
            !beforeIds.has(item.id) && new Date(item.createdAt).getTime() >= startedAt - 5000,
        )
        const notification = [...fresh].reverse().find((item) => item.type === 'notification_card')
        const payload = notification?.payload as NotificationCardPayload | undefined
        if (payload?.action) {
          notify(
            payload.action === 'created_opportunity'
              ? `已创建商机「${payload.displayName}」`
              : `已为「${payload.displayName}」追加第 ${payload.visitNo ?? 0} 次拜访`,
          )
        }
        return data.session.id
      } catch (err) {
        messages.value = messages.value.filter(
          (item) => item.id !== optimisticId && item.id !== typingId,
        )
        if (session && previous) {
          session.lastMessage = previous.lastMessage
          session.updatedAt = previous.updatedAt
        }
        failedText.value = clean
        notify(err instanceof Error ? err.message : '后端处理失败，请重试')
        return activeSessionId.value
      } finally {
        sending.value = false
      }
    }

    try {
      const session = await ensureSession()
      await appendMessage(session.id, 'user', 'user_text', clean)
      if (session.title === '新对话') {
        session.title = deriveTitle(clean)
        await saveSession(session)
      }
      void runMockPipeline(session, clean).catch((err: unknown) => {
        sending.value = false
        notify(err instanceof Error ? err.message : '处理失败，请重试')
      })
      return session.id
    } catch (err) {
      sending.value = false
      notify(err instanceof Error ? err.message : '发送失败，请重试')
      return activeSessionId.value
    }
  }

  async function uploadFile(file: File): Promise<string> {
    if (sending.value) return activeSessionId.value
    if (!useBackend) {
      notify('文件上传需要后端服务，请使用后端模式')
      return activeSessionId.value
    }
    sending.value = true
    failedText.value = ''
    const startedAt = Date.now()
    const beforeIds = new Set(messages.value.map((item) => item.id))
    const optimisticId = newId('temp')
    const typingId = newId('typing')
    let session: ChatSession | null = null
    let previous: { lastMessage?: string; updatedAt: string } | null = null
    try {
      session = await ensureSession()
      previous = { lastMessage: session.lastMessage, updatedAt: session.updatedAt }
      const now = nowIso()
      const optimistic: ChatMessage = {
        id: optimisticId,
        sessionId: session.id,
        role: 'user',
        type: 'user_file',
        content: file.name,
        payload: { fileName: file.name, size: file.size, mime: file.type },
        createdAt: now,
      }
      const typing: ChatMessage = {
        id: typingId,
        sessionId: session.id,
        role: 'assistant',
        type: 'assistant_typing',
        content: '正在读取并分析文件，请稍候…',
        createdAt: now,
      }
      messages.value.push(optimistic, typing)
      session.lastMessage = `[文件] ${file.name}`
      session.updatedAt = now
      const data = await chatBackend.uploadFile(session.id, file, newId('client'))
      const index = sessions.value.findIndex((item) => item.id === data.session.id)
      if (index >= 0) sessions.value[index] = data.session
      else sessions.value.unshift(data.session)
      if (activeSessionId.value === data.session.id) {
        messages.value = data.messages
      } else {
        const current = sessions.value.find((item) => item.id === data.session.id)
        if (current) current.unread = true
      }
      await caseStore.loadCases(true)
      const fresh = data.messages.filter(
        (item) => !beforeIds.has(item.id) && new Date(item.createdAt).getTime() >= startedAt - 5000,
      )
      const notification = [...fresh].reverse().find((item) => item.type === 'notification_card')
      const payload = notification?.payload as NotificationCardPayload | undefined
      if (payload?.action) {
        notify(
          payload.action === 'created_opportunity'
            ? `已创建商机「${payload.displayName}」`
            : `已为「${payload.displayName}」追加第 ${payload.visitNo ?? 0} 次拜访`,
        )
      }
      return data.session.id
    } catch (err) {
      messages.value = messages.value.filter(
        (item) => item.id !== optimisticId && item.id !== typingId,
      )
      if (session && previous) {
        session.lastMessage = previous.lastMessage
        session.updatedAt = previous.updatedAt
      }
      notify(err instanceof Error ? err.message : '文件处理失败，请重试')
      return activeSessionId.value
    } finally {
      sending.value = false
    }
  }

  function stop(): void {
    runToken += 1
    sending.value = false
  }

  function clearFailedText(): void {
    failedText.value = ''
  }

  function notify(text: string): void {
    toast.value = text
    if (toastTimer) clearTimeout(toastTimer)
    toastTimer = setTimeout(() => {
      toast.value = ''
    }, 3200)
  }

  async function clearCurrent(): Promise<void> {
    if (!activeSessionId.value) return
    if (useBackend) {
      await chatBackend.clearMessages(activeSessionId.value)
      messages.value = []
      return
    }
    await clearMessages(activeSessionId.value)
    messages.value = []
  }

  return {
    sessions,
    messages,
    activeSessionId,
    sending,
    search,
    toast,
    failedText,
    activeSession,
    sortedSessions,
    filteredSessions,
    init,
    createSession,
    selectSession,
    renameSession,
    removeSession,
    togglePin,
    sendMessage,
    uploadFile,
    stop,
    clearCurrent,
    clearFailedText,
  }
})
