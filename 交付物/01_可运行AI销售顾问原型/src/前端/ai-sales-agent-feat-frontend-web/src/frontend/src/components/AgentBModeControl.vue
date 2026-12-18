<script setup lang="ts">
import { computed } from 'vue'
import { useAgentBStore } from '@/stores/agentB'
import type { AgentBOutcomeMode } from '@/api/agentB'

const agentBStore = useAgentBStore()

const useLlm = computed({
  get: () => agentBStore.useLlm,
  set: (value: boolean) => agentBStore.setUseLlm(value),
})

const outcomeMode = computed({
  get: () => agentBStore.outcomeMode,
  set: (value: AgentBOutcomeMode) => agentBStore.setOutcomeMode(value),
})
</script>

<template>
  <div class="mode-control">
    <span class="muted small">Agent B</span>
    <el-switch v-model="useLlm" size="small" active-text="LLM" inactive-text="快速" />
    <el-select v-model="outcomeMode" size="small" style="width: 118px" :disabled="!useLlm">
      <el-option label="rule" value="rule" />
      <el-option label="hybrid" value="hybrid" />
      <el-option label="llm_only" value="llm_only" />
    </el-select>
    <span v-if="useLlm" class="muted small">约 18–23 秒，超时 65 秒</span>
  </div>
</template>

<style scoped>
.mode-control {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
