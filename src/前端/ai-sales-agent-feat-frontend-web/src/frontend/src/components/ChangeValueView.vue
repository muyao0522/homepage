<script setup lang="ts">
import type { ChangeValue } from '@/types/domain'

defineProps<{ value: ChangeValue }>()
</script>

<template>
  <span v-if="value === null" class="chip">首次出现</span>
  <span v-else-if="typeof value === 'string'" class="text">{{ value }}</span>
  <span v-else-if="Array.isArray(value)" class="list">
    <span v-for="item in value" :key="item" class="chip">{{ item }}</span>
  </span>
  <span v-else class="kv">
    <span v-for="(val, key) in value" :key="key" class="kv-row">
      <b>{{ key }}</b>
      <span>{{ val }}</span>
    </span>
  </span>
</template>

<style scoped>
.text {
  white-space: pre-wrap;
}

.list {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}

.kv {
  display: inline-flex;
  flex-direction: column;
  gap: 2px;
}

.kv-row {
  display: inline-flex;
  gap: 6px;
  font-size: 12px;
}

.kv-row b {
  color: var(--text-secondary);
  font-weight: 500;
}
</style>
