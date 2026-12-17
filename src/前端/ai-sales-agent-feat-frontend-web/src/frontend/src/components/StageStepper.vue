<script setup lang="ts">
import { computed } from 'vue'
import type { StageName } from '@/types/domain'
import { STAGES } from '@/types/domain'

const props = defineProps<{ current: StageName }>()

const currentIndex = computed(() => STAGES.indexOf(props.current as (typeof STAGES)[number]))
</script>

<template>
  <div class="stepper">
    <div
      v-for="(stage, index) in STAGES"
      :key="stage"
      class="step"
      :class="{
        done: currentIndex >= 0 && index < currentIndex,
        active: index === currentIndex,
        unknown: currentIndex < 0 && index === 0,
      }"
    >
      <div class="dot">
        <span v-if="currentIndex >= 0 && index < currentIndex">✓</span>
        <span v-else>{{ index + 1 }}</span>
      </div>
      <div class="label">{{ stage }}</div>
      <div v-if="index < STAGES.length - 1" class="line"></div>
    </div>
  </div>
</template>

<style scoped>
.stepper {
  display: flex;
  align-items: flex-start;
  gap: 0;
  padding: 6px 0 2px;
}

.step {
  position: relative;
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.dot {
  z-index: 1;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  background: #fff;
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 600;
}

.label {
  color: var(--text-muted);
  font-size: 12px;
  white-space: nowrap;
}

.line {
  position: absolute;
  top: 12px;
  left: calc(50% + 16px);
  right: calc(-50% + 16px);
  height: 2px;
  background: var(--border);
}

.done .dot {
  color: #fff;
  background: var(--brand);
  border-color: var(--brand);
}

.done .label {
  color: var(--brand-deep);
}

.done .line {
  background: var(--brand);
}

.active .dot {
  color: #fff;
  background: var(--brand);
  border-color: var(--brand);
  box-shadow: 0 0 0 4px rgba(108, 91, 246, 0.16);
}

.active .label {
  color: var(--brand-deep);
  font-weight: 600;
}

.unknown .dot {
  color: #a26100;
  border-color: #f0c27a;
  background: #fff4e0;
}
</style>
