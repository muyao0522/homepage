<script setup lang="ts">
import type { RiskLevel } from '@/types/domain'

defineProps<{ level: RiskLevel }>()

const labels: Record<RiskLevel, string> = {
  low: '低',
  medium: '中',
  high: '高',
  critical: '极高',
}
</script>

<template>
  <span class="level-tag" :class="level" title="等级为参考值，不用于风险排序">{{
    labels[level]
  }}</span>
</template>

<style scoped>
.level-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}

.low {
  color: #1c7c55;
  background: #e9f8f1;
}

.medium {
  color: #a26100;
  background: #fff4e0;
}

.high {
  color: #b4232a;
  background: #fdecee;
}

.critical {
  color: #fff;
  background: #b4232a;
}
</style>
