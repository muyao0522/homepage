<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useChatStore } from '@/stores/chat'
import { useCaseStore } from '@/stores/case'
import { chatBackend } from '@/api/chatBackend'
import mascotAvatar from '@/assets/mascot-avatar.png'
import type { ChatMessage } from '@/types/chat'
import SessionSidebar from './components/SessionSidebar.vue'
import MessageItem from './components/MessageItem.vue'
import Composer from './components/Composer.vue'

const chatStore = useChatStore()
const caseStore = useCaseStore()
const route = useRoute()
const router = useRouter()
const composerRef = ref<{ focus: () => void; setText: (value: string) => void }>()
const listRef = ref<HTMLElement>()

const sessionId = computed(() => String(route.params.sessionId ?? ''))
const examples = [
  '新建商机：某精密制造 MCP 平台，今天第一次拜访，客户说预算要推迟到下一季度',
  '给已有商机追加一次拜访：今天见了采购，预算批了',
  '帮我看看这个商机最大的风险',
]

const boundCaseId = computed(() => chatStore.activeSession?.caseId ?? '')
// 只有确认商机列表已加载成功后，才敢判断“商机已删除”，避免加载失败时误判。
const caseChecked = ref(false)
const caseDeleted = computed(
  () =>
    caseChecked.value &&
    Boolean(boundCaseId.value) &&
    !caseStore.cases.some((item) => item.caseId === boundCaseId.value),
)

const boundCaseText = computed(() => {
  if (!boundCaseId.value) return '未绑定商机'
  return caseDeleted.value
    ? `已绑定商机 ${boundCaseId.value}（已删除）`
    : `已绑定商机 ${boundCaseId.value}`
})

async function refreshBoundCase(): Promise<void> {
  caseChecked.value = false
  if (!boundCaseId.value) return
  await caseStore.loadCases(true)
  caseChecked.value = !caseStore.error
}

interface MessageGroup {
  kind: 'single' | 'assistant'
  messages: ChatMessage[]
}

// 连续的结构化卡片合并成一张大卡，避免一条回复被拆成多个独立卡片。
const messageGroups = computed<MessageGroup[]>(() => {
  const groups: MessageGroup[] = []
  for (const message of chatStore.messages) {
    const isAssistantCard =
      message.role === 'assistant' &&
      message.type !== 'assistant_text' &&
      message.type !== 'assistant_typing'
    if (!isAssistantCard) {
      groups.push({ kind: 'single', messages: [message] })
      continue
    }
    const last = groups[groups.length - 1]
    if (last?.kind === 'assistant') last.messages.push(message)
    else groups.push({ kind: 'assistant', messages: [message] })
  }
  return groups
})

onMounted(async () => {
  await chatStore.init()
  if (sessionId.value) {
    await chatStore.selectSession(sessionId.value)
  } else if (chatStore.sessions.length) {
    await router.replace(`/chat/${chatStore.sessions[0].id}`)
  }
  await refreshBoundCase()
})

watch(
  () => route.params.sessionId,
  async (value) => {
    const id = String(value ?? '')
    if (id && id !== chatStore.activeSessionId) {
      await chatStore.selectSession(id)
      await refreshBoundCase()
    }
  },
)

watch(
  () => chatStore.messages.length,
  async () => {
    await nextTick()
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  },
)

watch(
  () => chatStore.failedText,
  (value) => {
    if (!value) return
    composerRef.value?.setText(value)
    chatStore.clearFailedText()
  },
)

async function handleCreate(): Promise<void> {
  const session = await chatStore.createSession()
  await router.push(`/chat/${session.id}`)
}

async function handleSelect(id: string): Promise<void> {
  if (id === sessionId.value) return
  await router.push(`/chat/${id}`)
}

async function handleSend(text: string): Promise<void> {
  if (caseDeleted.value) {
    chatStore.toast = '该商机已被删除，只能查看对话，无法继续发送消息'
    return
  }
  const id = await chatStore.sendMessage(text)
  if (id && chatStore.activeSessionId === id && id !== sessionId.value) {
    await router.push(`/chat/${id}`)
  }
}

async function handleUpload(file: File): Promise<void> {
  if (caseDeleted.value) {
    chatStore.toast = '该商机已被删除，只能查看对话，无法继续上传文件'
    return
  }
  const id = await chatStore.uploadFile(file)
  if (id && chatStore.activeSessionId === id && id !== sessionId.value) {
    await router.push(`/chat/${id}`)
  }
}

async function handleRename(id: string, title: string): Promise<void> {
  await chatStore.renameSession(id, title)
}

async function handleDelete(id: string): Promise<void> {
  await chatStore.removeSession(id)
  if (chatStore.activeSessionId) return
  const next = chatStore.sortedSessions[0]
  await router.push(next ? `/chat/${next.id}` : '/chat')
}

async function handlePin(id: string): Promise<void> {
  await chatStore.togglePin(id)
}

function handleSearch(value: string): void {
  chatStore.search = value
}

async function handlePrompt(text: string): Promise<void> {
  if (!chatStore.activeSession) {
    const session = await chatStore.createSession()
    await router.push(`/chat/${session.id}`)
  }
  await nextTick()
  composerRef.value?.setText(text)
}

function focusComposer(): void {
  composerRef.value?.focus()
}

function openBoundCase(): void {
  if (caseDeleted.value) return
  const caseId = chatStore.activeSession?.caseId
  if (caseId) router.push(`/opportunities/${caseId}/risks`)
}

async function handleClear(): Promise<void> {
  if (!chatStore.messages.length) return
  if (!window.confirm('确定清空当前会话的消息吗？')) return
  await chatStore.clearCurrent()
}
</script>

<template>
  <div class="chat-page">
    <SessionSidebar
      :sessions="chatStore.filteredSessions"
      :active-id="chatStore.activeSessionId"
      :search="chatStore.search"
      @create="handleCreate"
      @select="handleSelect"
      @rename="handleRename"
      @delete="handleDelete"
      @pin="handlePin"
      @update:search="handleSearch"
    />

    <section class="chat-main card">
      <header class="chat-head">
        <div class="chat-title-wrap">
          <h1 class="chat-title">{{ chatStore.activeSession?.title ?? '新对话' }}</h1>
          <p class="muted small">
            {{ boundCaseText }} · {{ chatBackend.enabled ? '后端编排' : '本地 Mock' }}
          </p>
        </div>
        <div class="chat-head-actions">
          <el-select
            v-if="chatStore.sessions.length > 1"
            class="mobile-session"
            :model-value="chatStore.activeSessionId"
            size="small"
            @change="handleSelect"
          >
            <el-option
              v-for="item in chatStore.sortedSessions"
              :key="item.id"
              :label="item.title"
              :value="item.id"
            />
          </el-select>
          <span class="tag-demo">{{ chatBackend.enabled ? '后端编排' : 'Mock 流程' }}</span>
          <el-button
            v-if="chatStore.activeSession?.caseId && !caseDeleted"
            size="small"
            plain
            @click="openBoundCase"
          >
            查看商机
          </el-button>
          <el-button size="small" :disabled="!chatStore.messages.length" @click="handleClear">
            清空消息
          </el-button>
          <el-button size="small" type="primary" plain @click="handleCreate">新对话</el-button>
        </div>
      </header>

      <el-alert
        v-if="caseDeleted"
        class="case-deleted-alert"
        type="error"
        :closable="false"
        show-icon
        title="该商机已被删除，对话只能查看"
        :description="`绑定的商机 ${boundCaseId} 已不存在，无法继续发送消息或上传文件。历史记录仍可查看，如需继续记录请新建对话。`"
      />

      <div v-if="!chatStore.messages.length" class="chat-welcome">
        <div class="welcome-icon">
          <img :src="mascotAvatar" alt="商机顾问助手" />
        </div>
        <h2>用一句话记录商机</h2>
        <p class="muted">系统会自动识别“新建商机”还是“追加拜访”，抽取字段后生成风险与结局。</p>
        <div class="example-list">
          <button
            v-for="item in examples"
            :key="item"
            type="button"
            class="example-chip"
            @click="handlePrompt(item)"
          >
            {{ item }}
          </button>
        </div>
      </div>
      <div v-else ref="listRef" class="message-list">
        <template v-for="group in messageGroups" :key="group.messages[0].id">
          <div v-if="group.kind === 'assistant'" class="assistant-group-row">
            <div class="assistant-group-avatar">
              <img :src="mascotAvatar" alt="商机顾问助手" />
            </div>
            <div class="assistant-group card">
              <MessageItem
                v-for="(message, index) in group.messages"
                :key="message.id"
                :message="message"
                embedded
                :show-time="index === group.messages.length - 1"
                @continue="focusComposer"
              />
            </div>
          </div>
          <MessageItem v-else :message="group.messages[0]" @continue="focusComposer" />
        </template>
      </div>

      <Composer
        v-if="!caseDeleted"
        ref="composerRef"
        :sending="chatStore.sending"
        :stoppable="!chatBackend.enabled"
        @send="handleSend"
        @upload="handleUpload"
        @stop="chatStore.stop"
      />
      <div v-else class="readonly-bar">
        <span>该商机已被删除，只能查看历史对话，无法继续发送消息</span>
        <el-button size="small" type="primary" plain @click="handleCreate">新建对话</el-button>
      </div>
    </section>

    <Transition name="toast">
      <div v-if="chatStore.toast" class="chat-toast">{{ chatStore.toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.chat-page {
  position: relative;
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr);
  gap: 16px;
  max-width: 1440px;
  height: calc(100vh - 64px);
  margin: 0 auto;
  padding: 16px 20px;
}

.chat-main {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.chat-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--border);
}

.chat-title-wrap {
  min-width: 0;
}

.chat-title {
  margin: 0;
  overflow: hidden;
  font-size: 20px;
  font-weight: 700;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.chat-head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.mobile-session {
  display: none;
  width: 150px;
}

.case-deleted-alert {
  margin: 12px 20px 0;
  width: auto;
}

.readonly-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-top: 1px solid var(--border);
  background: #fff7f7;
  color: #a13b3b;
  font-size: 13px;
}

.chat-welcome {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 24px;
  text-align: center;
}

.welcome-icon {
  display: grid;
  place-items: center;
  width: 76px;
  height: 76px;
  margin-bottom: 14px;
  border-radius: 50%;
  overflow: hidden;
}

.welcome-icon img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.chat-welcome h2 {
  margin: 0 0 8px;
  font-size: 22px;
}

.chat-welcome p {
  max-width: 560px;
  margin: 0 auto;
}

.example-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: min(640px, 100%);
  margin-top: 22px;
}

.example-chip {
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fbfcff;
  color: var(--text-secondary);
  font-family: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background 0.15s ease,
    color 0.15s ease;
}

.example-chip:hover {
  border-color: rgba(108, 91, 246, 0.4);
  background: var(--brand-weak);
  color: var(--brand-deep);
}

.message-list {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 14px;
  width: 100%;
  max-width: 960px;
  min-height: 0;
  margin: 0 auto;
  padding: 18px 20px;
  overflow-y: auto;
}

.assistant-group-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
}

.assistant-group-avatar {
  flex: none;
  width: 36px;
  height: 36px;
  margin-top: 2px;
  overflow: hidden;
  border-radius: 50%;
  border: 1px solid rgba(108, 91, 246, 0.18);
  background: #f7f8ff;
}

.assistant-group-avatar img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.assistant-group {
  width: 100%;
  max-width: 680px;
  padding: 16px 18px;
}

.chat-toast {
  position: fixed;
  top: 78px;
  left: 50%;
  z-index: 40;
  padding: 10px 18px;
  border-radius: 10px;
  background: #1f2430;
  color: #fff;
  font-size: 13px;
  box-shadow: 0 8px 24px rgba(31, 36, 48, 0.2);
  transform: translateX(-50%);
}

.toast-enter-active,
.toast-leave-active {
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translate(-50%, -6px);
}

@media (max-width: 1180px) {
  .chat-page {
    grid-template-columns: 240px minmax(0, 1fr);
  }
}

@media (max-width: 820px) {
  .chat-page {
    grid-template-columns: minmax(0, 1fr);
    height: auto;
    min-height: calc(100vh - 64px);
    padding: 12px;
  }

  .session-side {
    display: none;
  }

  .mobile-session {
    display: inline-flex;
  }

  .chat-main {
    min-height: calc(100vh - 88px);
  }
}
</style>
