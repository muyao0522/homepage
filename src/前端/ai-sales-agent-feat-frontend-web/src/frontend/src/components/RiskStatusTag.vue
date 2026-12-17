<script setup lang="ts">
import type { RiskStatus } from '@/types/domain'

defineProps<{ status: RiskStatus }>()

const labels: Record<RiskStatus, string> = {
  present: '有风险',
  uncertain: '待确认',
  absent: '无风险',
}
</script>

<template>
  <span class="status-tag" :class="status">{{ labels[status] }}</span>
</template>

<style scoped>
.status-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.present {
  color: #b4232a;
  background: #fdecee;
  border: 1px solid #f6c9cd;
}

.uncertain {
  color: #626a7d;
  background: #f2f4f8;
  border: 1px solid #e1e5ee;
}

.absent {
  color: #1c7c55;
  background: #e9f8f1;
  border: 1px solid #bfe8d7;
}
</style>
