<script setup lang="ts">
import type { EvidenceIntegrity } from '@/types/domain'

defineProps<{ integrity: EvidenceIntegrity }>()

const labels: Record<EvidenceIntegrity, string> = {
  ok: '原文可定位',
  future: '引用越界',
  not_found: '原文未找到',
}
</script>

<template>
  <span class="integrity" :class="integrity">{{ labels[integrity] }}</span>
</template>

<style scoped>
.integrity {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.ok {
  color: #1c7c55;
  background: #e9f8f1;
}

.future {
  color: #a26100;
  background: #fff4e0;
}

.not_found {
  color: #b4232a;
  background: #fdecee;
}
</style>
