<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download, Upload } from '@element-plus/icons-vue'
import type { EvalSummary } from '@/types/domain'
import { RISK_LABELS } from '@/types/domain'
import { evalSummarySchema } from '@/api/schemas'
import { downloadText } from '@/utils/export'

const summary = ref<EvalSummary | null>(null)
const error = ref('')
const fileName = ref('')
const fileInput = ref<HTMLInputElement | null>(null)

const riskMacroF1 = computed(() => {
  if (!summary.value) return 0
  if (summary.value.riskOnly.macroF1 !== undefined) return summary.value.riskOnly.macroF1
  const values = summary.value.riskOnly.perClass.map((item) => item.f1)
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0
})

function percent(value?: number): string {
  if (value === undefined || Number.isNaN(value)) return '—'
  return `${(value * 100).toFixed(1)}%`
}

function riskLabel(key: string): string {
  return key in RISK_LABELS ? RISK_LABELS[key as keyof typeof RISK_LABELS] : key
}

function openPicker(): void {
  fileInput.value?.click()
}

async function onFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  fileName.value = file.name
  error.value = ''
  try {
    const parsed = JSON.parse(await file.text())
    summary.value = evalSummarySchema.parse(parsed) as unknown as EvalSummary
  } catch (err) {
    summary.value = null
    error.value = err instanceof Error ? err.message : '评测 JSON 解析失败'
  } finally {
    input.value = ''
  }
}

function downloadTemplate(): void {
  const template = {
    datasetVersion: 'student-dev-v1',
    model: { name: 'your-agent', version: '0.1.0', promptVersion: 'p1' },
    riskOnly: {
      perClass: ['budget', 'decision_chain', 'competition', 'timeline', 'relationship'].map(
        (key) => ({
          key,
          precision: 0,
          recall: 0,
          f1: 0,
          tp: 0,
          fp: 0,
          fn: 0,
        }),
      ),
      macroF1: 0,
    },
    outcomeOnlyGoldRisk: { n: 0, accuracy: 0, macroF1: 0 },
    endToEnd: { n: 0, accuracy: 0, macroF1: 0 },
    baseline: { name: 'direct-llm', riskMacroF1: 0, outcomeMacroF1: 0 },
    extra: { evidenceAccuracy: 0, leadTimeChanges: 0, hallucinationCount: 0 },
    cost: { tokens: 0, latencyMs: 0 },
    cases: [],
    errors: [],
  }
  downloadText(
    'eval_result_template.json',
    JSON.stringify(template, null, 2),
    'application/json;charset=utf-8',
  )
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h1 class="page-title">评测报告</h1>
      <p class="page-subtitle">
        Risk-only、Outcome-only（金标风险）、End-to-end（预测风险）三段式对照
      </p>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-button type="primary" :icon="Upload" @click="openPicker">导入评测 JSON</el-button>
        <el-button :icon="Download" @click="downloadTemplate">下载模板</el-button>
        <span class="muted small">{{ fileName || '未导入文件' }}</span>
        <span class="spacer"></span>
        <span class="tag-demo">冻结集由 EBG 独立验收</span>
      </div>
      <input ref="fileInput" type="file" accept="application/json,.json" hidden @change="onFile" />

      <div v-if="error" class="error-box">{{ error }}</div>

      <div v-if="summary" class="report">
        <div class="report-meta">
          <span class="chip">数据集 {{ summary.datasetVersion }}</span>
          <span class="chip">
            {{ summary.model.providerName ? `${summary.model.providerName} · ` : ''
            }}{{ summary.model.name }} / {{ summary.model.version }}
          </span>
          <span class="chip">prompt {{ summary.model.promptVersion }}</span>
          <span v-if="summary.model.temperature !== undefined" class="chip"
            >temperature {{ summary.model.temperature }}</span
          >
        </div>

        <div class="metric-grid">
          <div class="metric-card">
            <div class="metric-label">风险 macro-F1</div>
            <div class="metric-value num">{{ percent(riskMacroF1) }}</div>
            <div class="muted small">五类风险 F1 平均</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Outcome-only accuracy</div>
            <div class="metric-value num">{{ percent(summary.outcomeOnlyGoldRisk.accuracy) }}</div>
            <div class="muted small">
              金标风险输入 · macro-F1 {{ percent(summary.outcomeOnlyGoldRisk.macroF1) }}
            </div>
          </div>
          <div class="metric-card">
            <div class="metric-label">End-to-end accuracy</div>
            <div class="metric-value num">{{ percent(summary.endToEnd.accuracy) }}</div>
            <div class="muted small">
              预测风险输入 · macro-F1 {{ percent(summary.endToEnd.macroF1) }}
            </div>
          </div>
        </div>

        <h3 class="block-title">Risk-only · 五类风险</h3>
        <el-table :data="summary.riskOnly.perClass" size="small" border>
          <el-table-column label="风险类别" min-width="110">
            <template #default="{ row }">{{ riskLabel(row.key) }}</template>
          </el-table-column>
          <el-table-column label="Precision" width="110" align="right">
            <template #default="{ row }">{{ percent(row.precision) }}</template>
          </el-table-column>
          <el-table-column label="Recall" width="100" align="right">
            <template #default="{ row }">{{ percent(row.recall) }}</template>
          </el-table-column>
          <el-table-column label="F1" width="100" align="right">
            <template #default="{ row }">{{ percent(row.f1) }}</template>
          </el-table-column>
          <el-table-column prop="tp" label="TP" width="70" align="right" />
          <el-table-column prop="fp" label="FP" width="70" align="right" />
          <el-table-column prop="fn" label="FN" width="70" align="right" />
        </el-table>

        <div v-if="summary.baseline" class="baseline">
          <b>基线对照：{{ summary.baseline.name }}</b>
          <span class="muted small">
            风险 macro-F1 {{ percent(summary.baseline.riskMacroF1) }} · 结局 macro-F1
            {{ percent(summary.baseline.outcomeMacroF1) }}
          </span>
        </div>

        <div v-if="summary.extra || summary.cost" class="extra-grid">
          <div v-if="summary.extra" class="extra-card">
            <div class="block-title">附加指标</div>
            <div class="extra-row">
              <span>证据准确率</span><b>{{ percent(summary.extra.evidenceAccuracy) }}</b>
            </div>
            <div class="extra-row">
              <span>首次高风险提前量</span><b>{{ summary.extra.leadTimeChanges ?? '—' }} 条</b>
            </div>
            <div class="extra-row">
              <span>重大事实虚构</span><b>{{ summary.extra.hallucinationCount ?? '—' }} 项</b>
            </div>
          </div>
          <div v-if="summary.cost" class="extra-card">
            <div class="block-title">成本与耗时</div>
            <div class="extra-row">
              <span>Token</span><b>{{ summary.cost.tokens ?? '—' }}</b>
            </div>
            <div class="extra-row">
              <span>耗时</span><b>{{ summary.cost.latencyMs ?? '—' }} ms</b>
            </div>
          </div>
        </div>

        <div v-if="summary.cases?.length" class="cases">
          <h3 class="block-title">逐例结果</h3>
          <el-table :data="summary.cases" size="small" border>
            <el-table-column prop="caseId" label="案例" min-width="100" />
            <el-table-column label="风险 macro-F1" width="130" align="right">
              <template #default="{ row }">{{ percent(row.riskMacroF1) }}</template>
            </el-table-column>
            <el-table-column label="结局命中" width="100" align="center">
              <template #default="{ row }">{{ row.outcomeCorrect ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column label="错误类型" min-width="200">
              <template #default="{ row }">
                <span v-for="item in row.errorTypes" :key="item" class="chip">{{ item }}</span>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div v-if="summary.errors?.length" class="errors">
          <h3 class="block-title">错误分析</h3>
          <ul>
            <li v-for="(item, index) in summary.errors" :key="index">
              <b
                >{{ item.caseId }}<template v-if="item.seq"> #{{ item.seq }}</template></b
              >
              · {{ item.type }}：{{ item.description }}
            </li>
          </ul>
        </div>

        <p class="footnote">
          评测页只渲染导入的 JSON，不在前端计算金标指标；冻结集结果由 EBG 独立验收。
        </p>
      </div>

      <div v-else-if="!error" class="empty-box">
        <strong>还没有评测结果</strong>
        <span>导入 evals/result.json，或先下载模板查看字段结构。</span>
        <div style="margin-top: 12px">
          <el-button type="primary" :icon="Upload" @click="openPicker">导入评测 JSON</el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.error-box {
  padding: 10px 12px;
  border: 1px solid #f6c9cd;
  border-radius: 8px;
  background: #fdf2f3;
  color: #8f1d24;
  font-size: 12px;
}

.report {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.report-meta {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.metric-card {
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fbfcff;
}

.metric-label {
  color: var(--text-secondary);
  font-size: 12px;
}

.metric-value {
  margin: 4px 0 2px;
  color: var(--brand-deep);
  font-size: 28px;
  font-weight: 750;
}

.block-title {
  margin: 8px 0 8px;
  font-size: 15px;
  font-weight: 650;
}

.baseline {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fafbff;
  font-size: 12px;
}

.extra-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.extra-card {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 10px;
}

.extra-row {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 3px 0;
  color: var(--text-secondary);
  font-size: 12px;
}

.extra-row b {
  color: var(--text-primary);
}

.errors ul {
  margin: 0;
  padding-left: 18px;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.8;
}

.footnote {
  margin: 0;
  color: var(--text-muted);
  font-size: 11px;
}

@media (max-width: 820px) {
  .metric-grid,
  .extra-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
