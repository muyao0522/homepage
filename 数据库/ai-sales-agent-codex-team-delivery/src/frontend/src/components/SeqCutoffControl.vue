<script setup lang="ts">
import type { StageName } from '@/types/domain'

const props = defineProps<{
  modelValue: number
  min: number
  max: number
  date?: string
  stage?: StageName
  afterVisit?: number
}>()

const emit = defineEmits<{ 'update:modelValue': [value: number] }>()

function onChange(value: number | number[] | undefined): void {
  const next = Array.isArray(value) ? value[0] : value
  if (typeof next === 'number' && next !== props.modelValue) {
    emit('update:modelValue', next)
  }
}
</script>

<template>
  <div class="cutoff">
    <div class="cutoff-head">
      <span class="cutoff-title">
        截至第 <b class="num">{{ modelValue }}</b> 条记录
        <template v-if="afterVisit && afterVisit !== modelValue">
          · 第 <b class="num">{{ afterVisit }}</b> 次拜访
        </template>
      </span>
      <span class="muted small">{{ date }} · {{ stage }}</span>
    </div>
    <div class="cutoff-body">
      <el-slider
        :model-value="modelValue"
        :min="min"
        :max="max"
        :show-tooltip="false"
        class="cutoff-slider"
        @update:model-value="onChange"
      />
      <el-input-number
        v-if="max > 0"
        :key="max"
        :model-value="modelValue"
        :min="min"
        :max="max"
        size="small"
        controls-position="right"
        class="cutoff-input"
        @update:model-value="onChange"
      />
    </div>
  </div>
</template>

<style scoped>
.cutoff {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fbfcff;
}

.cutoff-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 4px;
}

.cutoff-title {
  font-size: 13px;
  color: var(--text-secondary);
}

.cutoff-title b {
  color: var(--brand-deep);
  font-size: 16px;
}

.cutoff-body {
  display: flex;
  align-items: center;
  gap: 12px;
}

.cutoff-slider {
  flex: 1;
}

.cutoff-input {
  width: 92px;
}
</style>
