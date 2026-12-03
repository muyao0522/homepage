<script setup lang="ts">
import { computed, watch } from 'vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import { useAgentBStore } from '@/stores/agentB'
import { isCustomCase } from '@/mocks/customCases'
import { USE_MOCK } from '@/api/client'
import { RISK_KEYS, RISK_LABELS, OUTCOME_COLORS, type OutcomeLabel } from '@/types/domain'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import AgentBModeControl from '@/components/AgentBModeControl.vue'
import { formatPercent, formatSeqVisit } from '@/utils/format'

import type { EChartsOption } from 'echarts'
import BaseChart from '@/components/BaseChart.vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'

use([CanvasRenderer, LineChart, GridComponent, TooltipComponent])

const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()
const agentBStore = useAgentBStore()

// 数据库分析（PostgreSQL）里的结局就是基准，不再实时调 Agent B
const dbOutcome = computed(
  () =>
    !USE_MOCK &&
    analysisStore.bundle?.meta?.modelVersion === 'postgres' &&
    Boolean(analysisStore.bundle?.outcomes?.length),
)
const usingAgent = computed(() => !USE_MOCK && !dbOutcome.value && !isCustomCase(caseStore.caseId))
const snapshot = computed(() => analysisStore.getSnapshot(caseStore.selectedSeq))
const localPrediction = computed(() => analysisStore.getOutcome(caseStore.selectedSeq))
const agentOutcome = computed(() => agentBStore.result?.outcome ?? null)
const prediction = computed(() => (usingAgent.value ? agentOutcome.value : localPrediction.value))
// 对话商机（custom_db_）的结局来自对话后端落库的 Agent B 结果，不是前端 Mock
const chatBackendOutcome = computed(
  () =>
    !usingAgent.value &&
    !USE_MOCK &&
    analysisStore.bundle?.meta?.modelVersion === 'risk_judge_v1' &&
    Boolean(analysisStore.bundle?.outcomes?.length),
)

const agentLoading = computed(() => usingAgent.value && agentBStore.status === 'loading')
const agentError = computed(() =>
  usingAgent.value && agentBStore.status === 'error' ? agentBStore.error : '',
)
const outcomeErrorMessage = computed(() => agentBStore.result?.validation.outcome_error ?? '')
const outcomeInvalid = computed(
  () =>
    usingAgent.value &&
    agentBStore.status === 'success' &&
    agentBStore.result?.validation.outcome_ok === false,
)
const confidenceText = computed(() => {
  const value = agentOutcome.value?.confidence
  if (!value) return ''
  const map: Record<string, string> = { high: '高', medium: '中', low: '低' }
  return map[value.toLowerCase()] ?? value
})
const drivers = computed(() => agentOutcome.value?.drivers ?? [])
const apiFailure = computed(() => {
  const outcome = agentBStore.result?.outcome
  if (!outcome?.api_failed) return ''
  return outcome.failure_reason ?? '模型调用失败，已降级为规则结果。'
})
const sourceLabel = computed(() => {
  if (dbOutcome.value) return 'Agent B · 数据库'
  if (usingAgent.value) {
    const mode = agentBStore.result?.meta.outcome_mode ?? 'rule'
    return `Agent B · ${mode}`
  }
  if (chatBackendOutcome.value) return 'Agent B · 后端落库'
  return isCustomCase(caseStore.caseId) ? '本地推演' : 'Mock 规则'
})

watch(
  [
    () => caseStore.caseId,
    () => caseStore.selectedSeq,
    () => snapshot.value,
    () => agentBStore.useLlm,
    () => agentBStore.outcomeMode,
  ],
  async () => {
    if (!usingAgent.value) {
      agentBStore.clearActive()
      return
    }
    const current = snapshot.value
    if (!current) {
      agentBStore.clearActive()
      return
    }
    await agentBStore.load(caseStore.caseId, current)
  },
  { immediate: true },
)

function retry(): void {
  const current = snapshot.value
  if (!current) return
  void agentBStore.load(caseStore.caseId, current, {}, true)
}

const presentRisks = computed(() => {
  const snapshot = analysisStore.getSnapshot(caseStore.selectedSeq)
  if (!snapshot) return []
  return RISK_KEYS.filter((key) => snapshot.risks[key].status === 'present').map((key) => ({
    key,
    risk: snapshot.risks[key],
  }))
})

const trendPoints = computed(() =>
  (analysisStore.bundle?.outcomes ?? []).filter(
    (item) => item.seq <= caseStore.selectedSeq && item.prob_win !== undefined,
  ),
)

const chartOption = computed<EChartsOption>(() => ({
  grid: { left: 36, right: 16, top: 16, bottom: 28 },
  tooltip: { trigger: 'axis' },
  xAxis: {
    type: 'category',
    data: trendPoints.value.map((item) => `#${item.seq}`),
    axisLabel: { fontSize: 10, color: '#8b93a7' },
    axisLine: { lineStyle: { color: '#e8eaf2' } },
  },
  yAxis: {
    type: 'value',
    min: 0,
    max: 1,
    axisLabel: { fontSize: 10, color: '#8b93a7' },
    splitLine: { lineStyle: { color: '#f0f2f8' } },
  },
  series: [
    {
      type: 'line',
      smooth: true,
      symbolSize: 4,
      data: trendPoints.value.map((item) => item.prob_win ?? null),
      lineStyle: { color: '#6c5bf6', width: 2 },
      itemStyle: { color: '#6c5bf6' },
      areaStyle: { color: 'rgba(108, 91, 246, 0.08)' },
    },
  ],
}))

const history = computed(() =>
  (analysisStore.bundle?.outcomes ?? [])
    .filter((item) => item.seq <= caseStore.selectedSeq)
    .slice(-6)
    .reverse(),
)

function outcomeColor(label?: OutcomeLabel): string {
  return label ? OUTCOME_COLORS[label] : 'var(--text-secondary)'
}
</script>

<template>
  <div class="section-card">
    <div class="head-row">
      <div>
        <h2 class="card-title">结局预测</h2>
        <p class="muted small intro">
          基于截至{{
            formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit)
          }}的风险快照预测可能结局；预测不是承诺。
        </p>
      </div>
      <div class="head-meta">
        <AgentBModeControl v-if="usingAgent" />
        <span class="chip">{{ sourceLabel }}</span>
        <span class="chip"
          >截至{{ formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit) }}</span
        >
      </div>
    </div>

    <div v-if="agentLoading" class="outcome-grid">
      <div class="outcome-card state-card">
        <div class="outcome-label">结局生成中</div>
        <div class="muted small">正在调用 Agent B（规则模式）…</div>
      </div>
    </div>

    <div v-else-if="agentError" class="outcome-grid">
      <div class="outcome-card state-card">
        <div class="outcome-label">结局生成失败</div>
        <div class="error-text">{{ agentError }}</div>
        <el-button size="small" @click="retry">重试</el-button>
      </div>
    </div>

    <div v-else-if="outcomeInvalid" class="outcome-grid">
      <div class="outcome-card state-card">
        <div class="outcome-label">暂无法预测</div>
        <div class="error-text">{{ outcomeErrorMessage || 'Agent B 未返回有效结局。' }}</div>
        <el-button size="small" @click="retry">重试</el-button>
      </div>
    </div>

    <div v-else-if="prediction" class="outcome-grid">
      <div class="outcome-card">
        <div class="outcome-label">预测结局</div>
        <div class="outcome-value" :style="{ color: outcomeColor(prediction.pred_outcome) }">
          {{ prediction.pred_outcome }}
        </div>
        <div class="muted small">
          {{
            usingAgent
              ? 'Agent B 基于当前风险快照与证据生成。'
              : chatBackendOutcome
                ? 'Agent B 基于对话落库的风险快照生成。'
                : '本地规则推演，仅用于演示。'
          }}
          <template v-if="confidenceText"> · 置信度 {{ confidenceText }}</template>
        </div>
      </div>

      <div class="prob-card">
        <div class="outcome-label">赢单概率</div>
        <template v-if="prediction.prob_win !== undefined">
          <div class="prob-value num">{{ formatPercent(prediction.prob_win) }}</div>
          <div class="prob-bar">
            <div
              class="prob-fill"
              :style="{ width: `${Math.round(prediction.prob_win * 100)}%` }"
            ></div>
          </div>
          <div class="muted small">
            {{
              usingAgent
                ? '概率来自 Agent B 结局模型。'
                : chatBackendOutcome
                  ? '概率来自 Agent B（对话后端落库）。'
                  : '概率来自本地 Mock 规则，仅用于演示。'
            }}
          </div>
        </template>
        <div v-else class="muted small no-prob">当前预测未提供概率，不显示占位数字。</div>
      </div>
    </div>

    <div v-else class="empty-box">
      <strong>暂无结局预测</strong>
      <span>{{
        usingAgent ? '当前快照没有可用的 Agent B 结果。' : '请先生成当前快照的分析结果。'
      }}</span>
    </div>

    <div class="lower-grid">
      <div class="basis-card">
        <h3 class="panel-title">预测依据</h3>
        <div v-if="drivers.length" class="basis-list">
          <div v-for="(driver, index) in drivers" :key="index" class="basis-item">
            <div class="muted small">{{ driver }}</div>
          </div>
        </div>
        <div v-else-if="presentRisks.length" class="basis-list">
          <div v-for="item in presentRisks" :key="item.key" class="basis-item">
            <div class="basis-head">
              <b>{{ RISK_LABELS[item.key] }}</b>
              <RiskLevelTag :level="item.risk.level" />
            </div>
            <div class="muted small">{{ item.risk.claim }}</div>
          </div>
        </div>
        <div v-else class="muted small">当前快照没有 present 风险；仍需关注待确认项。</div>
        <div v-if="apiFailure" class="warn-text">{{ apiFailure }}</div>
        <p class="disclaimer">预测不是承诺，不代表客户已选型。</p>
      </div>

      <div class="trend-card">
        <h3 class="panel-title">赢单概率趋势{{ usingAgent ? '（本地推演）' : '' }}</h3>
        <div v-if="trendPoints.length >= 2" class="chart-box">
          <BaseChart :option="chartOption" />
        </div>
        <div v-else class="empty-inline">概率数据不足，暂不绘制趋势。</div>
        <p v-if="usingAgent" class="disclaimer">
          逐帧批量结局接口待提供，趋势仍为本地规则推演，不代表 Agent B 的逐帧结果。
        </p>
      </div>
    </div>

    <div class="history">
      <span class="muted small">{{ usingAgent ? '最近快照（本地推演）：' : '最近快照：' }}</span>
      <button
        v-for="item in history"
        :key="item.seq"
        type="button"
        class="history-item"
        :class="{ active: item.seq === caseStore.selectedSeq }"
        @click="caseStore.setSeq(item.seq)"
      >
        <span>#{{ item.seq }}</span>
        <b :style="{ color: outcomeColor(item.pred_outcome) }">{{ item.pred_outcome }}</b>
        <span class="muted">{{ formatPercent(item.prob_win) }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.head-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.intro {
  margin: -6px 0 14px;
}

.head-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.state-card {
  grid-column: 1 / -1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.error-text {
  color: #b4232a;
  font-size: 12px;
}

.warn-text {
  margin-top: 8px;
  color: #a26100;
  font-size: 12px;
}

.outcome-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.outcome-card,
.prob-card {
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fbfcff;
}

.outcome-label {
  margin-bottom: 6px;
  color: var(--text-secondary);
  font-size: 12px;
}

.outcome-value {
  margin-bottom: 4px;
  font-size: 34px;
  font-weight: 750;
  letter-spacing: 1px;
}

.prob-value {
  margin-bottom: 8px;
  color: var(--brand-deep);
  font-size: 34px;
  font-weight: 750;
}

.prob-bar {
  height: 8px;
  margin-bottom: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: #e9e6ff;
}

.prob-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #9184f9, #6c5bf6);
}

.no-prob {
  margin-top: 18px;
}

.lower-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 14px;
  margin-top: 14px;
}

.basis-card,
.trend-card {
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
}

.panel-title {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 650;
}

.basis-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.basis-item {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fafbff;
}

.basis-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 3px;
  font-size: 12px;
}

.chart-box {
  height: 190px;
}

.empty-inline {
  padding: 26px 12px;
  border-radius: 8px;
  background: #fafbff;
  color: var(--text-secondary);
  font-size: 12px;
  text-align: center;
}

.disclaimer {
  margin: 12px 0 0;
  color: var(--text-muted);
  font-size: 11px;
}

.history {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}

.history-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: #fff;
  font-size: 11px;
  cursor: pointer;
}

.history-item.active {
  border-color: rgba(108, 91, 246, 0.45);
  background: var(--brand-weak);
}

@media (max-width: 780px) {
  .outcome-grid,
  .lower-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
