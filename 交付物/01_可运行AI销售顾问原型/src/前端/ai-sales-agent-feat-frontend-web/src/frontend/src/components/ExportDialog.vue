<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import { useScenarioStore } from '@/stores/scenario'
import { useStrategyStore } from '@/stores/strategy'
import { RISK_KEYS, type RiskKey } from '@/types/domain'
import { formatSeqVisit } from '@/utils/format'
import {
  buildOutcomeCsv,
  buildReportMarkdown,
  buildRiskJsonl,
  downloadText,
  validateBundle,
} from '@/utils/export'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()
const scenarioStore = useScenarioStore()
const strategyStore = useStrategyStore()

const prefix = ref('')
const doRisk = ref(true)
const doOutcome = ref(true)
const doReport = ref(true)

const bundle = computed(() => analysisStore.bundle)
const snapshot = computed(() => analysisStore.getSnapshot(caseStore.selectedSeq))
const topRisk = computed<RiskKey | null>(() => {
  if (!snapshot.value) return null
  return RISK_KEYS.find((key) => snapshot.value!.risks[key].status === 'present') ?? 'budget'
})
const strategies = computed(() => {
  if (!snapshot.value || !topRisk.value) return undefined
  return strategyStore.get(caseStore.caseId, snapshot.value.seq, topRisk.value)
})
const errors = computed(() => (bundle.value ? validateBundle(bundle.value) : ['暂无分析结果']))
const preview = computed(() => {
  if (!bundle.value) return ''
  return buildRiskJsonl(bundle.value).split('\n').slice(0, 3).join('\n')
})

watch(
  () => props.modelValue,
  async (open) => {
    if (!open || !snapshot.value || !topRisk.value || strategies.value) return
    await strategyStore.load(caseStore.caseId, snapshot.value, topRisk.value)
  },
)

function baseName(): string {
  const clean = prefix.value.trim().replace(/[\\/:*?"<>|]/g, '')
  return `${clean ? `${clean}_` : ''}${caseStore.caseId}`
}

function close(): void {
  emit('update:modelValue', false)
}

async function download(): Promise<void> {
  if (!bundle.value || !snapshot.value || errors.value.length > 0) return
  const base = baseName()
  if (doRisk.value) {
    downloadText(
      `${base}_risk_predictions.jsonl`,
      buildRiskJsonl(bundle.value),
      'application/x-ndjson;charset=utf-8',
    )
  }
  if (doOutcome.value) {
    downloadText(
      `${base}_outcome_predictions.csv`,
      buildOutcomeCsv(bundle.value),
      'text/csv;charset=utf-8',
    )
  }
  if (doReport.value) {
    let currentStrategies = strategies.value
    if (!currentStrategies && topRisk.value) {
      currentStrategies =
        (await strategyStore.load(caseStore.caseId, snapshot.value, topRisk.value)) ?? undefined
    }
    downloadText(
      `${base}_analysis.md`,
      buildReportMarkdown(
        bundle.value,
        snapshot.value,
        currentStrategies,
        scenarioStore.result ?? undefined,
      ),
      'text/markdown;charset=utf-8',
    )
  }
  close()
}
</script>

<template>
  <el-dialog
    :model-value="props.modelValue"
    title="导出分析结果"
    width="760px"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-alert
      type="warning"
      :closable="false"
      show-icon
      title="前端导出仅用于核对与演示，最终提交以 run_pipeline.py 产物为准。"
    />

    <div class="export-body">
      <div class="export-row">
        <span class="export-label">文件名前缀</span>
        <el-input v-model="prefix" placeholder="可选，例如 学号_姓名" clearable />
      </div>

      <div class="export-row">
        <span class="export-label">导出内容</span>
        <div class="export-checks">
          <el-checkbox v-model="doRisk">风险预测 JSONL</el-checkbox>
          <el-checkbox v-model="doOutcome">结局预测 CSV</el-checkbox>
          <el-checkbox v-model="doReport">Markdown 分析报告</el-checkbox>
        </div>
      </div>

      <div class="export-meta">
        <span>案例：{{ caseStore.caseId }}</span>
        <span>轨迹：{{ bundle?.risks.length ?? 0 }} 条</span>
        <span
          >当前快照：{{ formatSeqVisit(snapshot?.seq ?? 0, caseStore.selectedAfterVisit) }}</span
        >
      </div>

      <div v-if="errors.length" class="export-errors">
        <div class="export-errors-title">校验未通过（{{ errors.length }} 项）</div>
        <ul>
          <li v-for="item in errors.slice(0, 8)" :key="item">{{ item }}</li>
        </ul>
      </div>

      <div v-else class="export-ok">Schema 校验通过，可导出。</div>

      <div class="export-preview">
        <div class="export-preview-title">风险 JSONL 预览（前 3 行）</div>
        <pre>{{ preview }}</pre>
      </div>
    </div>

    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button type="primary" :disabled="errors.length > 0" @click="download">下载</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.export-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  margin-top: 16px;
}

.export-row {
  display: flex;
  align-items: center;
  gap: 14px;
}

.export-label {
  width: 84px;
  color: var(--text-secondary);
  font-size: 13px;
}

.export-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.export-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8f9fd;
  color: var(--text-secondary);
  font-size: 12px;
}

.export-errors {
  padding: 10px 12px;
  border: 1px solid #f6c9cd;
  border-radius: 8px;
  background: #fdf2f3;
  color: #8f1d24;
  font-size: 12px;
}

.export-errors-title {
  margin-bottom: 4px;
  font-weight: 600;
}

.export-errors ul {
  margin: 0;
  padding-left: 18px;
}

.export-ok {
  padding: 9px 12px;
  border: 1px solid #bfe8d7;
  border-radius: 8px;
  background: #eefaf4;
  color: #1c7c55;
  font-size: 12px;
}

.export-preview-title {
  margin-bottom: 6px;
  color: var(--text-secondary);
  font-size: 12px;
}

.export-preview pre {
  max-height: 180px;
  overflow: auto;
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #0f1420;
  color: #d9e2ff;
  font-family: Consolas, monospace;
  font-size: 11px;
  line-height: 1.6;
}
</style>
