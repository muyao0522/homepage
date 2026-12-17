<script setup lang="ts">
import { Cpu } from '@element-plus/icons-vue'

defineProps<{
  configured: boolean
  providerName?: string
  model?: string
}>()
</script>

<template>
  <RouterLink class="model-badge" :class="{ empty: !configured }" to="/settings/models">
    <el-icon><Cpu /></el-icon>
    <span v-if="configured">{{ providerName }} · {{ model }}</span>
    <span v-else>未配置模型</span>
  </RouterLink>
</template>

<style scoped>
.model-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 220px;
  padding: 3px 10px;
  overflow: hidden;
  border: 1px solid rgba(108, 91, 246, 0.2);
  border-radius: 999px;
  background: var(--brand-weak);
  color: var(--brand-deep);
  font-size: 11px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition:
    border-color 0.15s ease,
    background 0.15s ease;
}

.model-badge:hover {
  border-color: rgba(108, 91, 246, 0.5);
  background: #ebe7ff;
}

.model-badge.empty {
  border-color: #f0c27a;
  background: #fff8ec;
  color: #a26100;
}
</style>
