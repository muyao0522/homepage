<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import { useStrategyStore } from '@/stores/strategy'
import { useAgentBStore } from '@/stores/agentB'
import { isCustomCase } from '@/mocks/customCases'
import { USE_MOCK } from '@/api/client'
import { isDatabaseCase } from '@/api/savedVisits'
import { RISK_KEYS, RISK_LABELS, type RiskKey, type Strategy } from '@/types/domain'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import RiskStatusTag from '@/components/RiskStatusTag.vue'
import StrategyBoardV2 from '@/components/StrategyBoardV2.vue'
import AgentBModeControl from '@/components/AgentBModeControl.vue'
import { formatSeqVisit } from '@/utils/format'

const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()
const strategyStore = useStrategyStore()
const agentBStore = useAgentBStore()

const selectedKey = ref<RiskKey>('budget')
const savedCase = computed(() => isDatabaseCase(caseStore.caseId))
const savedReport = computed(() => analysisStore.bundle?.savedReports?.[caseStore.selectedSeq])
const savedComparisonFields = [
  ['适用条件', 'preconditions'],
  ['潜在收益', 'expected_gain'],
  ['代价', 'cost'],
  ['新风险', 'new_risks'],
  ['验证信号', 'validation_signal'],
  ['止损条件', 'stop_loss'],
] as const
const usingAgent = computed(() => !savedCase.value && !USE_MOCK && !isCustomCase(caseStore.caseId))
const snapshot = computed(() => analysisStore.getSnapshot(caseStore.selectedSeq))

watch(
  [
    () => caseStore.caseId,
    () => caseStore.selectedSeq,
    () => snapshot.value,
    () => agentBStore.useLlm,
    () => agentBStore.outcomeMode,
  ],
  async () => {
    if (savedCase.value) return
    if (usingAgent.value) {
      const current = snapshot.value
      if (!current) {
        agentBStore.clearActive()
        return
      }
      await agentBStore.load(caseStore.caseId, current)
      return
    }
    if (!snapshot.value) return
    const top = RISK_KEYS.find((key) => snapshot.value!.risks[key].status === 'present') ?? 'budget'
    selectedKey.value = top
    await strategyStore.load(caseStore.caseId, snapshot.value, top)
  },
  { immediate: true },
)

watch(selectedKey, async (key) => {
  if (usingAgent.value || savedCase.value) return
  if (!snapshot.value) return
  await strategyStore.load(caseStore.caseId, snapshot.value, key)
})

function retryStrategy(): void {
  const current = snapshot.value
  if (!current) return
  void agentBStore.load(caseStore.caseId, current, {}, true)
}

const bundle = computed(() =>
  snapshot.value
    ? strategyStore.get(caseStore.caseId, snapshot.value.seq, selectedKey.value)
    : undefined,
)

const selectedRisk = computed(() => snapshot.value?.risks[selectedKey.value])

const comparisonRows = computed(() => {
  if (!bundle.value) return []
  const [a, b] = bundle.value.strategies
  const rows: { label: string; a: string; b: string }[] = [
    { label: '适用条件', a: a.conditions.join(' / '), b: b.conditions.join(' / ') },
    { label: '潜在收益', a: a.benefits.join(' / '), b: b.benefits.join(' / ') },
    { label: '代价', a: a.costs.join(' / '), b: b.costs.join(' / ') },
    { label: '新风险', a: a.newRisks.join(' / '), b: b.newRisks.join(' / ') },
    { label: '验证信号', a: a.validationSignals.join(' / '), b: b.validationSignals.join(' / ') },
    { label: '止损条件', a: a.stopConditions.join(' / '), b: b.stopConditions.join(' / ') },
  ]
  return rows
})

function strategyActions(strategy: Strategy): string {
  return strategy.actions
    .map(
      (action) => `${action.owner} ${action.dueInDays} 天内对 ${action.target}：${action.action}`,
    )
    .join('；')
}

const actionsA = computed(() => {
  const first = bundle.value?.strategies[0]
  return first ? strategyActions(first) : ''
})

const actionsB = computed(() => {
  const second = bundle.value?.strategies[1]
  return second ? strategyActions(second) : ''
})
</script>

<template>
  <div class="section-card">
    <div class="head-row">
      <div>
        <h2 class="card-title">策略对比</h2>
        <p class="muted small intro">
          针对一个主风险生成两条实质不同的行动策略，并按统一维度比较条件、收益与代价。
        </p>
      </div>
      <span class="tag-demo">{{
        savedCase
          ? '数据库历史结果'
          : usingAgent
            ? 'Agent B · strategy_bundle_v2'
            : 'Mock 策略（演示）'
      }}</span>
    </div>

    <div class="toolbar">
      <span v-if="savedReport" class="muted small">
        主风险：{{ RISK_LABELS[savedReport.primary_risk.category] }}
      </span>
      <template v-else-if="!usingAgent && !savedCase">
        <span class="muted small">主风险</span>
        <el-select v-model="selectedKey" style="width: 180px">
          <el-option v-for="key in RISK_KEYS" :key="key" :label="RISK_LABELS[key]" :value="key" />
        </el-select>
        <RiskStatusTag v-if="selectedRisk" :status="selectedRisk.status" />
        <RiskLevelTag v-if="selectedRisk" :level="selectedRisk.level" />
        <span v-if="selectedRisk" class="level-hint">参考</span>
      </template>
      <span v-else class="muted small">主风险由 Agent B 计算</span>
      <AgentBModeControl v-if="usingAgent" />
      <span class="spacer"></span>
      <span class="muted small"
        >截至{{ formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit) }}</span
      >
    </div>

    <template v-if="savedCase">
      <template v-if="savedReport">
        <div class="strategy-grid">
          <article
            v-for="strategy in savedReport.strategies"
            :key="strategy.strategy_id"
            class="strategy-card"
          >
            <h3 class="strategy-title">{{ strategy.title }}</h3>
            <p class="strategy-summary">{{ strategy.what_first }}</p>
            <p>{{ strategy.action_1_2w }}</p>
          </article>
        </div>
        <div class="compare-wrap">
          <table class="compare-table">
            <thead>
              <tr>
                <th>比较维度</th>
                <th v-for="strategy in savedReport.strategies" :key="strategy.strategy_id">
                  {{ strategy.title }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="[label, field] in savedComparisonFields" :key="field">
                <th scope="row">{{ label }}</th>
                <td v-for="strategy in savedReport.strategies" :key="strategy.strategy_id">
                  {{ strategy[field] }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <div v-else class="empty-box">这次拜访暂无已保存的策略。</div>
    </template>
    <StrategyBoardV2
      v-else-if="usingAgent"
      :result="agentBStore.result"
      :loading="agentBStore.status === 'loading'"
      :error="agentBStore.error"
      @retry="retryStrategy"
    />

    <template v-else>
      <div v-if="bundle" class="strategy-grid">
        <article
          v-for="strategy in bundle.strategies"
          :key="strategy.id"
          class="strategy-card"
          :class="{ recommended: bundle.recommended === strategy.id }"
        >
          <div class="strategy-head">
            <span class="strategy-id">策略 {{ strategy.id }}</span>
            <span v-if="bundle.recommended === strategy.id" class="chip recommend-chip">推荐</span>
          </div>
          <h3 class="strategy-title">{{ strategy.title }}</h3>
          <p class="strategy-summary">{{ strategy.summary }}</p>

          <div class="strategy-block">
            <div class="block-label">下一步行动</div>
            <ul class="action-list">
              <li v-for="(action, index) in strategy.actions" :key="index">
                <b>{{ action.owner }}</b> · {{ action.dueInDays }} 天内 → {{ action.target }}
                <div class="muted small">{{ action.action }}；验证：{{ action.result }}</div>
              </li>
            </ul>
          </div>
        </article>
      </div>

      <div v-if="bundle && comparisonRows.length" class="compare-wrap">
        <table class="compare-table">
          <thead>
            <tr>
              <th>比较维度</th>
              <th>策略 A</th>
              <th>策略 B</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in comparisonRows" :key="row.label">
              <td class="dim">{{ row.label }}</td>
              <td>{{ row.a || '—' }}</td>
              <td>{{ row.b || '—' }}</td>
            </tr>
            <tr>
              <td class="dim">下一步行动</td>
              <td>{{ actionsA }}</td>
              <td>{{ actionsB }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="bundle" class="strategy-foot">
        <div>
          <b>推荐：策略 {{ bundle.recommended }}</b>
          <span class="muted small">（基于当前风险等级与证据完整度的 Mock 判断）</span>
        </div>
        <div class="pending">
          <span class="muted small">待确认事项：</span>
          <span v-for="item in bundle.pending" :key="item" class="chip">{{ item }}</span>
        </div>
      </div>

      <div v-else-if="strategyStore.loading" class="empty-box">
        <strong>正在生成策略…</strong>
        <span>根据当前主风险与证据生成 A/B 两条策略。</span>
      </div>

      <div v-else-if="strategyStore.error" class="empty-box">
        <strong>策略生成失败</strong>
        <span>{{ strategyStore.error }}</span>
      </div>

      <div v-else class="empty-box">
        <strong>暂无可用策略</strong>
        <span>请先加载案例并生成风险快照。</span>
      </div>
    </template>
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

.level-hint {
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 500;
}

.strategy-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.strategy-card {
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fff;
}

.strategy-card.recommended {
  border-color: rgba(108, 91, 246, 0.55);
  box-shadow: 0 6px 18px rgba(108, 91, 246, 0.12);
}

.strategy-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.strategy-id {
  color: var(--brand-deep);
  font-size: 12px;
  font-weight: 700;
}

.recommend-chip {
  color: #fff;
  background: var(--brand);
}

.strategy-title {
  margin: 0 0 6px;
  font-size: 16px;
}

.strategy-summary {
  margin: 0 0 12px;
  color: var(--text-secondary);
  font-size: 13px;
}

.strategy-block {
  padding-top: 10px;
  border-top: 1px dashed var(--border);
}

.block-label {
  margin-bottom: 6px;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.action-list {
  margin: 0;
  padding-left: 18px;
  font-size: 12px;
  line-height: 1.7;
}

.compare-wrap {
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: 10px;
}

.compare-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.compare-table th,
.compare-table td {
  padding: 9px 11px;
  border-bottom: 1px solid var(--border);
  text-align: left;
  vertical-align: top;
}

.compare-table th {
  background: #fafbff;
  color: var(--text-secondary);
  font-weight: 600;
}

.compare-table tbody tr:last-child td {
  border-bottom: none;
}

.compare-table .dim {
  width: 120px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.strategy-foot {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  font-size: 13px;
}

.pending {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

@media (max-width: 820px) {
  .strategy-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
