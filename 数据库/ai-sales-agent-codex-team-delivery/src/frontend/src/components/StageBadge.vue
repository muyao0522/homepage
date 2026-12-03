<script setup lang="ts">
import type { StageName } from '@/types/domain'
import { STAGES } from '@/types/domain'

const props = defineProps<{ stage: StageName }>()
const known = STAGES.includes(props.stage as (typeof STAGES)[number])
</script>

<template>
  <span class="stage-badge" :class="{ unknown: !known }">
    {{ stage }}
    <span v-if="!known" class="unknown-hint">未知阶段</span>
  </span>
</template>

<style scoped>
.stage-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 9px;
  border-radius: 6px;
  color: var(--brand-deep);
  background: var(--brand-weak);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}

.stage-badge.unknown {
  color: #a26100;
  background: #fff4e0;
}

.unknown-hint {
  font-size: 10px;
}
</style>
