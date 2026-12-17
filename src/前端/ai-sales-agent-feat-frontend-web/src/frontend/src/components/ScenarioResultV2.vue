<script setup lang="ts">
import { computed } from 'vue'
import type { AgentBStrategyBundle, AgentBWhatIfResult } from '@/api/agentBSchemas'
import { agentBStrategyBundleSchema } from '@/api/agentBSchemas'
import { riskEntrySchema } from '@/api/schemas'
import { RISK_KEYS, RISK_LABELS, type RiskEntry, type RiskKey } from '@/types/domain'
import RiskLevelTag from './RiskLevelTag.vue'
import RiskStatusTag from './RiskStatusTag.vue'
import { formatPercent } from '@/utils/format'

const props = defineProps<{
  result: AgentBWhatIfResult | null
  loading: boolean
  error: string
  includeOutcome: boolean
}>()

defineEmits<{ retry: [] }>()

interface DiffRow {
  key: RiskKey
  before: RiskEntry
  after: RiskEntry
  changed: boolean
}

function readRisks(value: Record<string, unknown> | undefined): Record<string, unknown> | null {
  if (!value) return null
  const risks = value.risks
  if (risks && typeof risks === 'object' && !Array.isArray(risks)) {
    return risks as Record<string, unknown>
  }
  return null
}

const outcomes = computed(() => props.result?.outcomes ?? null)
const diffSummary = computed(() => {
  const summary = props.result?.diff?.summary
  return typeof summary === 'string' ? summary : ''
})

const rows = computed<DiffRow[]>(() => {
  const before = readRisks(props.result?.before)
  const after = readRisks(props.result?.after)
  if (!before || !after) return []
  const result: DiffRow[] = []
  for (const key of RISK_KEYS) {
    const parsedBefore = riskEntrySchema.safeParse(before[key])
    const parsedAfter = riskEntrySchema.safeParse(after[key])
    if (!parsedBefore.success || !parsedAfter.success) continue
    result.push({
      key,
      before: parsedBefore.data,
      after: parsedAfter.data,
      changed:
        parsedBefore.data.status !== parsedAfter.data.status ||
        parsedBefore.data.level !== parsedAfter.data.level ||
        parsedBefore.data.claim !== parsedAfter.data.claim,
    })
  }
  return result
})

const changedRows = computed(() => rows.value.filter((row) => row.changed))
const unchangedRows = computed(() => rows.value.filter((row) => !row.changed))

const strategy = computed<AgentBStrategyBundle | null>(() => {
  const response = props.result?.response
  if (!response) return null
  const candidate = (response as Record<string, unknown>).strategy ?? response
  const parsed = agentBStrategyBundleSchema.safeParse(candidate)
  return parsed.success ? parsed.data : null
})

const outcomeErrors = computed(() => {
  const value = props.result?.outcome_errors
  if (!value) return []
  return Object.entries(value).map(([key, item]) => {
    if (typeof item === 'string') return `${key}：${item}`
    if (item && typeof item === 'object' && 'message' in item) {
      return `${key}：${String((item as { message: unknown }).message)}`
    }
    return key
  })
})
</script>

<template>
  <div v-if="loading" class="state-box">
    <strong>正在运行复测…</strong>
    <span>Agent B 正在按变体条件重新计算风险与策略。</span>
  </div>

  <div v-else-if="error" class="state-box">
    <strong>复测失败</strong>
    <span>{{ error }}</span>
    <el-button size="small" @click="$emit('retry')">重试</el-button>
  </div>

  <div v-else-if="!result" class="state-box">
    <strong>尚未运行复测</strong>
    <span>选择变体条件或点击快捷变体，查看风险与结局如何变化。</span>
  </div>

  <div v-else class="result">
    <div class="result-head">
      <h3 class="panel-title">复测结果</h3>
      <span class="chip">{{ result.preset ?? '自定义变体' }}</span>
      <span v-if="diffSummary" class="chip">{{ diffSummary }}</span>
    </div>

    <div v-if="outcomes" class="outcome-row">
      <span class="muted small">结局预测</span>
      <span class="outcome-pill">{{ outcomes.before.pred_outcome }}</span>
      <span class="arrow">→</span>
      <span class="outcome-pill after">{{ outcomes.after.pred_outcome }}</span>
      <span class="muted small">
        赢单概率 {{ formatPercent(outcomes.before.prob_win) }} →
        {{ formatPercent(outcomes.after.prob_win) }}
      </span>
    </div>
    <div v-else class="muted small outcome-note">
      {{
        includeOutcome
          ? 'Agent B 未返回结局对比（可能生成失败，见下方提示）。'
          : '本次复测未请求结局对比，可打开「对比结局」后重跑。'
      }}
    </div>

    <div v-if="rows.length" class="diff-grid">
      <div class="diff-col">
        <div class="diff-title changed">变化的风险（{{ changedRows.length }}）</div>
        <div v-if="changedRows.length" class="diff-list">
          <div v-for="row in changedRows" :key="row.key" class="diff-item">
            <div class="diff-item-head">
              <b>{{ RISK_LABELS[row.key] }}</b>
              <span class="risk-tags">
                <RiskStatusTag :status="row.before.status" />
                <RiskLevelTag :level="row.before.level" />
                <span class="arrow">→</span>
                <RiskStatusTag :status="row.after.status" />
                <RiskLevelTag :level="row.after.level" />
              </span>
            </div>
            <div class="muted small">{{ row.after.claim || row.before.claim }}</div>
          </div>
        </div>
        <div v-else class="muted small">没有风险状态变化。</div>
      </div>

      <div class="diff-col">
        <div class="diff-title unchanged">未变化的风险（{{ unchangedRows.length }}）</div>
        <div class="unchanged-list">
          <div v-for="row in unchangedRows" :key="row.key" class="unchanged-item">
            <span>{{ RISK_LABELS[row.key] }}</span>
            <span class="risk-tags">
              <RiskStatusTag :status="row.after.status" />
              <RiskLevelTag :level="row.after.level" />
            </span>
          </div>
        </div>
      </div>
    </div>
    <div v-else class="muted small">
      Agent B 返回的 before/after 不是可解析的风险快照，暂无法展示风险对比。
    </div>

    <div v-if="strategy" class="strategy-summary">
      <h3 class="panel-title">变体后的策略</h3>
      <div class="summary-row">
        <span class="muted small">主风险</span>
        <b>{{ RISK_LABELS[strategy.main_risk.category] }}</b>
        <RiskStatusTag :status="strategy.main_risk.status" />
        <RiskLevelTag :level="strategy.main_risk.level" />
        <span v-if="strategy.main_risk.tie" class="chip">并列</span>
        <span class="chip">推荐 {{ strategy.comparison.recommendation }}</span>
      </div>
      <p class="muted small">{{ strategy.main_risk.reason }}</p>
      <p class="muted small">{{ strategy.comparison.recommendation_reason }}</p>
      <div class="muted small">下一次拜访目标：{{ strategy.next_visit.goal }}</div>
    </div>

    <div v-if="outcomeErrors.length" class="error-list">
      <div class="muted small">结局对比提示：</div>
      <ul>
        <li v-for="item in outcomeErrors" :key="item">{{ item }}</li>
      </ul>
    </div>

    <p class="disclaimer">变体为模拟条件，不代表真实结果；未变化的风险保留基线结论。</p>
  </div>
</template>

<style scoped>
.state-box {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 18px;
  border: 1px dashed var(--border);
  border-radius: 10px;
  background: #fbfcff;
  font-size: 13px;
}

.result {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}

.result-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.panel-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.outcome-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 10px 0 14px;
}

.outcome-note {
  margin: 10px 0 14px;
}

.outcome-pill {
  padding: 2px 10px;
  border-radius: 999px;
  background: #f2f4f8;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.outcome-pill.after {
  background: var(--brand-weak);
  color: var(--brand-deep);
}

.arrow {
  color: var(--text-muted);
}

.diff-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.diff-col {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 10px;
}

.diff-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 650;
}

.diff-title.changed {
  color: #b4232a;
}

.diff-title.unchanged {
  color: #1c7c55;
}

.diff-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.diff-item {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fff7f7;
}

.diff-item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 2px;
  font-size: 12px;
}

.risk-tags {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
  align-items: center;
}

.unchanged-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.unchanged-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
}

.strategy-summary {
  margin-top: 14px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 10px;
}

.summary-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin: 8px 0;
}

.error-list {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fff8ec;
  color: #a26100;
  font-size: 12px;
}

.error-list ul {
  margin: 4px 0 0;
  padding-left: 18px;
}

.disclaimer {
  margin: 12px 0 0;
  color: var(--text-muted);
  font-size: 11px;
}

@media (max-width: 820px) {
  .diff-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
