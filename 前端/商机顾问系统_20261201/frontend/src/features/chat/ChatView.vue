<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { MagicStick } from '@element-plus/icons-vue'
import { useChatStore } from '@/stores/chat'
import { chatBackend } from '@/api/chatBackend'
import SessionSidebar from './components/SessionSidebar.vue'
import MessageItem from './components/MessageItem.vue'
import Composer from './components/Composer.vue'
import ContextPanel from './components/ContextPanel.vue'

const chatStore = useChatStore()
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

onMounted(async () => {
  await chatStore.init()
  if (sessionId.value) {
    await chatStore.selectSession(sessionId.value)
  } else if (chatStore.sessions.length) {
    await router.replace(`/chat/${chatStore.sessions[0].id}`)
  }
})

watch(
  () => route.params.sessionId,
  async (value) => {
    const id = String(value ?? '')
    if (id && id !== chatStore.activeSessionId) {
      await chatStore.selectSession(id)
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

async function handleCreate(): Promise<void> {
  const session = await chatStore.createSession()
  await router.push(`/chat/${session.id}`)
}

async function handleSelect(id: string): Promise<void> {
  if (id === sessionId.value) return
  await router.push(`/chat/${id}`)
}

async function handleSend(text: string): Promise<void> {
  const id = await chatStore.sendMessage(text)
  if (id && id !== sessionId.value) {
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
            {{
              chatStore.activeSession?.caseId
                ? `已绑定商机 ${chatStore.activeSession.caseId}`
                : '未绑定商机'
            }}
            · {{ chatBackend.enabled ? '后端编排' : '本地 Mock' }}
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
          <el-button size="small" :disabled="!chatStore.messages.length" @click="handleClear">
            清空消息
          </el-button>
          <el-button size="small" type="primary" plain @click="handleCreate">新对话</el-button>
        </div>
      </header>

      <div v-if="!chatStore.messages.length" class="chat-welcome">
        <div class="welcome-icon">
          <el-icon><MagicStick /></el-icon>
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
        <MessageItem
          v-for="message in chatStore.messages"
          :key="message.id"
          :message="message"
          @continue="focusComposer"
        />
      </div>

      <Composer
        ref="composerRef"
        :sending="chatStore.sending"
        @send="handleSend"
        @stop="chatStore.stop"
      />
    </section>

    <ContextPanel
      :session="chatStore.activeSession"
      :risk="chatStore.lastRisk"
      :outcome="chatStore.lastOutcome"
      :message-count="chatStore.messages.length"
    />

    <Transition name="toast">
      <div v-if="chatStore.toast" class="chat-toast">{{ chatStore.toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.chat-page {
  position: relative;
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr) 300px;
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
  width: 56px;
  height: 56px;
  margin-bottom: 14px;
  border-radius: 18px;
  background: var(--brand-weak);
  color: var(--brand);
  font-size: 26px;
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
  min-height: 0;
  padding: 18px 20px;
  overflow-y: auto;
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

  .context-panel {
    display: none;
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
