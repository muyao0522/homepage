<script setup lang="ts">
import { computed } from 'vue'
import type { AgentBResult, AgentBStrategy } from '@/api/agentBSchemas'
import { RISK_LABELS, type RiskKey } from '@/types/domain'
import RiskStatusTag from './RiskStatusTag.vue'
import RiskLevelTag from './RiskLevelTag.vue'

const props = defineProps<{
  result: AgentBResult | null
  loading: boolean
  error: string
}>()

defineEmits<{ retry: [] }>()

const strategy = computed(() => props.result?.strategy ?? null)
const strategyOk = computed(() => props.result?.validation.strategy_ok ?? false)
const strategyError = computed(() => props.result?.validation.strategy_error ?? '')
const warnings = computed(() => props.result?.validation.strategy_warnings ?? [])
const strategies = computed(() => strategy.value?.strategies ?? [])
const mainRisk = computed(() => strategy.value?.main_risk ?? null)
const runnerUp = computed(() => mainRisk.value?.runner_up ?? null)
const secondary = computed(() => strategy.value?.secondary_risks ?? [])
const comparison = computed(() => strategy.value?.comparison ?? null)
const nextVisit = computed(() => strategy.value?.next_visit ?? null)
const factBoundary = computed(() => strategy.value?.fact_boundary ?? null)
const pending = computed(() => strategy.value?.pending_questions ?? [])
const mode = computed(() => strategy.value?.mode)

const llmMeta = computed<Record<string, unknown> | null>(() => {
  const value = props.result?.meta.strategy_llm
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : null
})
const llmFallback = computed(() => llmMeta.value?.fallback === true)
const llmError = computed(() => {
  const value = llmMeta.value?.error
  return typeof value === 'string' && value ? value : ''
})

function riskLabel(key: RiskKey): string {
  return RISK_LABELS[key] ?? key
}

function basisText(basis: AgentBStrategy['actions'][number]['basis']): string {
  if (basis.type === 'evidence') return `seq ${basis.seq}：「${basis.quote}」`
  return `待补缺口：${basis.gap}`
}
</script>

<template>
  <div v-if="loading" class="state-box">
    <strong>正在生成策略…</strong>
    <span>Agent B 正在基于当前风险快照生成结局与 A/B 策略。</span>
  </div>

  <div v-else-if="error" class="state-box">
    <strong>策略生成失败</strong>
    <span>{{ error }}</span>
    <el-button size="small" @click="$emit('retry')">重试</el-button>
  </div>

  <div v-else-if="!result" class="state-box">
    <strong>暂无 Agent B 策略</strong>
    <span>请先加载案例并生成当前快照。</span>
  </div>

  <div v-else-if="!strategyOk || !strategy || !mainRisk" class="state-box">
    <strong>暂无法生成策略</strong>
    <span>{{ strategyError || 'Agent B 未返回有效策略。' }}</span>
    <el-button size="small" @click="$emit('retry')">重试</el-button>
  </div>

  <template v-else>
    <div v-if="mode === 'information_insufficient'" class="mode-banner">
      信息不足：先补齐关键信息，再推进策略。
    </div>

    <div v-if="warnings.length" class="warning-box">
      <div class="warning-title">策略提示</div>
      <ul>
        <li v-for="item in warnings" :key="item">{{ item }}</li>
      </ul>
    </div>

    <div v-if="llmFallback" class="warning-box">
      <div class="warning-title">LLM 降级</div>
      <div>LLM 策略生成失败，已回退到规则策略。{{ llmError }}</div>
    </div>

    <div class="card main-risk">
      <div class="card-head">
        <div>
          <div class="card-label">主风险（Agent B 判定）</div>
          <div class="main-title">
            {{ riskLabel(mainRisk.category) }}
            <RiskStatusTag :status="mainRisk.status" />
            <RiskLevelTag :level="mainRisk.level" />
            <span class="level-hint">参考</span>
            <span v-if="mainRisk.tie" class="tie-chip">并列</span>
          </div>
        </div>
        <span class="chip">{{ mainRisk.priority_band }} · {{ mainRisk.priority_rule }}</span>
      </div>
      <p class="reason">{{ mainRisk.reason }}</p>
      <p class="muted small">{{ mainRisk.why_main }}</p>
      <div v-if="mainRisk.evidence_refs.length" class="ref-row">
        <span class="small-label">证据</span>
        <span
          v-for="ref in mainRisk.evidence_refs"
          :key="`${ref.seq}-${ref.quote}`"
          class="ref-chip"
        >
          seq {{ ref.seq }}：「{{ ref.quote }}」
        </span>
      </div>
      <div v-if="runnerUp" class="runner-up">
        <span class="small-label">次优风险</span>
        <span>{{ riskLabel(runnerUp.category) }}</span>
        <RiskStatusTag :status="runnerUp.status" />
        <RiskLevelTag :level="runnerUp.level" />
        <span class="muted small">{{ mainRisk.why_not_runner_up }}</span>
      </div>
    </div>

    <div v-if="secondary.length" class="card">
      <div class="card-label">其它风险处理</div>
      <div class="tag-list">
        <span v-for="item in secondary" :key="item.category" class="secondary-item">
          {{ riskLabel(item.category) }}
          <RiskStatusTag :status="item.status" />
          <RiskLevelTag :level="item.level" />
          <span class="action-chip">{{ item.action }}</span>
        </span>
      </div>
    </div>

    <div class="strategy-grid">
      <article
        v-for="item in strategies"
        :key="item.id"
        class="strategy-card"
        :class="{ recommended: comparison?.recommendation === item.id }"
      >
        <div class="strategy-head">
          <span class="strategy-id">策略 {{ item.id }}</span>
          <span v-if="comparison?.recommendation === item.id" class="chip recommend-chip"
            >推荐</span
          >
        </div>
        <h3 class="strategy-title">{{ item.name }}</h3>
        <div class="strategy-meta muted small">
          {{ item.archetype }} · 目标风险：{{ riskLabel(item.target_risk) }}
        </div>
        <p class="strategy-summary">{{ item.suitability }}</p>
        <p class="muted small">顺序：{{ item.sequence_rationale }}</p>

        <div class="block">
          <div class="block-label">下一步行动</div>
          <ol class="action-list">
            <li v-for="(action, index) in item.actions" :key="index">
              <div>
                <b>{{ action.when }}</b> · {{ action.who }}
              </div>
              <div>{{ action.what }}</div>
              <div class="muted small">
                产出：{{ action.output }}；依据：{{ basisText(action.basis) }}
              </div>
              <div class="muted small">为什么：{{ action.why }}</div>
            </li>
          </ol>
        </div>

        <div class="block">
          <div class="block-label">前提</div>
          <div class="tag-list">
            <span v-for="item2 in item.prerequisites" :key="item2" class="chip">{{ item2 }}</span>
          </div>
        </div>

        <div class="block">
          <div class="block-label">收益 / 代价</div>
          <div class="muted small">收益：{{ item.benefits.join('；') }}</div>
          <div class="muted small">指标：{{ item.benefit_metrics.join('；') }}</div>
          <div class="muted small">代价：{{ item.costs.join('；') }}</div>
          <div class="muted small">
            代价拆解：时间 {{ item.cost_breakdown.time }}；资源
            {{ item.cost_breakdown.resource }}；关系
            {{ item.cost_breakdown.relationship }}；机会成本
            {{ item.cost_breakdown.opportunity_cost }}
          </div>
        </div>

        <div class="block">
          <div class="block-label">新风险 / 验证 / 止损</div>
          <div class="muted small">新风险：{{ item.new_risks.join('；') }}</div>
          <div class="muted small">验证：{{ item.verification }}</div>
          <div class="muted small">止损：{{ item.stop_condition }}</div>
        </div>
      </article>
    </div>

    <div v-if="comparison" class="compare-wrap">
      <div class="card-label">A/B 对比</div>
      <table class="compare-table">
        <thead>
          <tr>
            <th>维度</th>
            <th>策略 A</th>
            <th>策略 B</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in comparison.matrix" :key="row.dimension">
            <td class="dim">{{ row.dimension }}</td>
            <td>{{ row.A }}</td>
            <td>{{ row.B }}</td>
          </tr>
        </tbody>
      </table>
      <div class="compare-foot">
        <div>
          <b>推荐：策略 {{ comparison.recommendation }}</b>
          — {{ comparison.recommendation_reason }}
        </div>
        <div class="muted small">不选另一条：{{ comparison.why_not_other }}</div>
        <div class="tag-list">
          <span v-for="item in comparison.switch_conditions" :key="item" class="chip">{{
            item
          }}</span>
        </div>
      </div>
    </div>

    <div v-if="nextVisit" class="card next-visit">
      <div class="card-label">下一次拜访（策略 {{ nextVisit.strategy_id }}）</div>
      <p class="goal">{{ nextVisit.goal }}</p>
      <div class="next-grid">
        <div>
          <span class="small-label">议程</span>
          <ul>
            <li v-for="item in nextVisit.agenda" :key="item">{{ item }}</li>
          </ul>
        </div>
        <div>
          <span class="small-label">要问的问题</span>
          <ul>
            <li v-for="item in nextVisit.questions" :key="item">{{ item }}</li>
          </ul>
        </div>
        <div>
          <span class="small-label">期望产出</span>
          <ul>
            <li v-for="item in nextVisit.desired_outputs" :key="item">{{ item }}</li>
          </ul>
        </div>
        <div>
          <span class="small-label">跟进</span>
          <ul>
            <li v-for="(item, index) in nextVisit.follow_ups" :key="index">
              {{ item.when }} · {{ item.what }} → {{ item.output }}
            </li>
          </ul>
        </div>
      </div>
      <div class="muted small">
        负责人：{{ nextVisit.owner }} · 时间：{{ nextVisit.timing }} · 成功信号：{{
          nextVisit.success_signal
        }}
      </div>
    </div>

    <div v-if="factBoundary" class="card">
      <div class="card-label">事实边界</div>
      <div class="fact-grid">
        <div>
          <span class="small-label">已知</span>
          <ul>
            <li v-for="item in factBoundary.known" :key="item">{{ item }}</li>
          </ul>
        </div>
        <div>
          <span class="small-label">假设</span>
          <ul>
            <li v-for="item in factBoundary.assumptions" :key="item">{{ item }}</li>
          </ul>
        </div>
        <div>
          <span class="small-label">不能声称</span>
          <ul>
            <li v-for="item in factBoundary.not_claimed" :key="item">{{ item }}</li>
          </ul>
        </div>
      </div>
    </div>

    <div v-if="pending.length" class="pending">
      <span class="muted small">待确认问题：</span>
      <span v-for="item in pending" :key="item" class="chip">{{ item }}</span>
    </div>
  </template>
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

.mode-banner {
  margin-bottom: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fff8ec;
  color: #a26100;
  font-size: 13px;
}

.warning-box {
  margin-bottom: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fff8ec;
  color: #a26100;
  font-size: 12px;
}

.warning-title {
  margin-bottom: 4px;
  font-weight: 650;
}

.warning-box ul,
.next-grid ul,
.fact-grid ul {
  margin: 4px 0 0;
  padding-left: 18px;
}

.card {
  margin-bottom: 12px;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fff;
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.card-label {
  margin-bottom: 6px;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.3px;
}

.main-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 18px;
  font-weight: 700;
}

.level-hint {
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 500;
}

.tie-chip {
  padding: 1px 8px;
  border-radius: 999px;
  background: #fff4e0;
  color: #a26100;
  font-size: 11px;
  font-weight: 600;
}

.reason {
  margin: 8px 0 4px;
  font-size: 14px;
  line-height: 1.7;
}

.ref-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.ref-chip {
  padding: 2px 8px;
  border-radius: 999px;
  background: #f2f4f8;
  color: var(--text-secondary);
  font-size: 11px;
}

.small-label {
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 600;
}

.runner-up {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--border);
  font-size: 12px;
}

.tag-list {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.secondary-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: #fafbff;
  font-size: 11px;
}

.action-chip {
  padding: 0 6px;
  border-radius: 999px;
  background: var(--brand-weak);
  color: var(--brand-deep);
  font-weight: 600;
}

.strategy-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 12px;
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
  margin: 0 0 4px;
  font-size: 16px;
}

.strategy-meta {
  margin-bottom: 6px;
}

.strategy-summary {
  margin: 0 0 6px;
  color: var(--text-secondary);
  font-size: 13px;
}

.block {
  margin-top: 10px;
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
  margin-bottom: 12px;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow-x: auto;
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

.compare-table .dim {
  width: 110px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.compare-foot {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
  font-size: 12px;
}

.goal {
  margin: 4px 0 10px;
  font-size: 14px;
  font-weight: 600;
}

.next-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 10px;
  font-size: 12px;
}

.fact-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  font-size: 12px;
}

.pending {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 12px;
}

@media (max-width: 820px) {
  .strategy-grid,
  .next-grid,
  .fact-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
