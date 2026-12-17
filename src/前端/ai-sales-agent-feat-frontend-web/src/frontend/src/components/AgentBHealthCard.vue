<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { agentB } from '@/api/agentB'
import type { AgentBHealth } from '@/api/agentBSchemas'
import { USE_MOCK } from '@/api/client'

const status = ref<'idle' | 'loading' | 'ok' | 'error'>('idle')
const health = ref<AgentBHealth | null>(null)
const error = ref('')

async function check(): Promise<void> {
  if (USE_MOCK) {
    status.value = 'idle'
    return
  }
  status.value = 'loading'
  error.value = ''
  try {
    health.value = await agentB.health()
    status.value = 'ok'
  } catch (err) {
    error.value = err instanceof Error ? err.message : '健康检查失败'
    status.value = 'error'
  }
}

onMounted(() => {
  void check()
})
</script>

<template>
  <div class="health-card">
    <div class="health-head">
      <div>
        <div class="health-title">Agent B 服务状态</div>
        <div class="muted small">GET /api/agent-b/health</div>
      </div>
      <el-button size="small" :loading="status === 'loading'" @click="check">重新检查</el-button>
    </div>
    <div v-if="USE_MOCK" class="health-line muted small">Mock 模式：不连接 Agent B。</div>
    <div v-else-if="status === 'loading'" class="health-line">正在检查…</div>
    <div v-else-if="status === 'error'" class="health-line error">{{ error }}</div>
    <div v-else-if="health" class="health-line">
      <span class="dot" :class="health.ok ? 'ok' : 'bad'"></span>
      {{ health.ok ? '可用' : '异常' }} · {{ health.service }} ·
      {{ health.contract_version }}
    </div>
    <div v-else class="health-line muted small">尚未检查。</div>
  </div>
</template>

<style scoped>
.health-card {
  margin-bottom: 16px;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fbfcff;
}

.health-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.health-title {
  margin-bottom: 2px;
  font-size: 14px;
  font-weight: 650;
}

.health-line {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  font-size: 13px;
}

.health-line.error {
  color: #b4232a;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #c0c6d4;
}

.dot.ok {
  background: #1c7c55;
}

.dot.bad {
  background: #b4232a;
}
</style>
