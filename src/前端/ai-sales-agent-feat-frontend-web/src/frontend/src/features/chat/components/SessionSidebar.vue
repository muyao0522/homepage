<script setup lang="ts">
import dayjs from 'dayjs'
import { MoreFilled, Plus, Search } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import type { ChatSession } from '@/types/chat'

defineProps<{
  sessions: ChatSession[]
  activeId: string
  search: string
}>()

const emit = defineEmits<{
  create: []
  select: [id: string]
  rename: [id: string, title: string]
  delete: [id: string]
  pin: [id: string]
  'update:search': [value: string]
}>()

const caseStore = useCaseStore()

function caseName(caseId?: string): string {
  if (!caseId) return ''
  return caseStore.cases.find((item) => item.caseId === caseId)?.displayName ?? caseId
}

function formatTime(value: string): string {
  return dayjs(value).format('MM-DD HH:mm')
}

function onSearch(event: Event): void {
  const target = event.target as HTMLInputElement
  emit('update:search', target.value)
}

function handleCommand(command: string, session: ChatSession): void {
  if (command === 'rename') {
    const title = window.prompt('重命名会话', session.title)
    if (title?.trim()) emit('rename', session.id, title.trim())
    return
  }
  if (command === 'pin') {
    emit('pin', session.id)
    return
  }
  if (command === 'delete') {
    if (window.confirm(`确定删除会话「${session.title}」吗？`)) emit('delete', session.id)
  }
}
</script>

<template>
  <aside class="session-side card">
    <div class="side-head">
      <div class="side-title">对话</div>
      <el-button
        type="primary"
        size="small"
        :icon="Plus"
        data-testid="chat-new"
        @click="emit('create')"
      >
        新对话
      </el-button>
    </div>

    <div class="search-box">
      <el-icon><Search /></el-icon>
      <input
        :value="search"
        class="search-input"
        placeholder="搜索会话 / 商机"
        aria-label="搜索会话"
        @input="onSearch"
      />
    </div>

    <div class="session-list">
      <div
        v-for="session in sessions"
        :key="session.id"
        class="session-item"
        :class="{ active: session.id === activeId }"
        role="button"
        tabindex="0"
        data-testid="chat-session-item"
        @click="emit('select', session.id)"
        @keydown.enter="emit('select', session.id)"
      >
        <div class="session-main">
          <div class="session-title">
            <span v-if="session.pinned" class="pin">置顶</span>
            <span>{{ session.title }}</span>
            <span v-if="session.unread" class="unread" aria-label="未读"></span>
          </div>
          <div class="session-meta">
            <span>{{ formatTime(session.updatedAt) }}</span>
            <span v-if="session.caseId" class="chip">{{ caseName(session.caseId) }}</span>
          </div>
        </div>
        <el-dropdown trigger="click" @command="handleCommand($event, session)">
          <span class="more" @click.stop>
            <el-icon><MoreFilled /></el-icon>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="rename">重命名</el-dropdown-item>
              <el-dropdown-item command="pin">
                {{ session.pinned ? '取消置顶' : '置顶' }}
              </el-dropdown-item>
              <el-dropdown-item command="delete" divided>删除</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>

      <div v-if="!sessions.length" class="side-empty">
        还没有会话<br />
        点击“新对话”开始
      </div>
    </div>
  </aside>
</template>

<style scoped>
.session-side {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.side-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 16px 16px 10px;
}

.side-title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 12px 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: #fbfcff;
  color: var(--text-muted);
}

.search-input {
  width: 100%;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13px;
}

.session-list {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-height: 0;
  padding: 0 8px 10px;
  overflow-y: auto;
}

.session-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  padding: 10px;
  border: 1px solid transparent;
  border-radius: 10px;
  cursor: pointer;
  transition:
    background 0.15s ease,
    border-color 0.15s ease;
}

.session-item:hover {
  background: #faf9ff;
}

.session-item.active {
  border-color: rgba(108, 91, 246, 0.18);
  background: var(--brand-weak);
}

.session-main {
  flex: 1;
  min-width: 0;
}

.session-title {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow: hidden;
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.session-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 11px;
}

.pin {
  padding: 0 5px;
  border-radius: 4px;
  background: #fff4e0;
  color: #a26100;
  font-size: 10px;
}

.unread {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--brand);
}

.more {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  color: var(--text-muted);
}

.more:hover {
  background: #fff;
  color: var(--brand-deep);
}

.side-empty {
  padding: 28px 12px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.8;
  text-align: center;
}
</style>
