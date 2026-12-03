<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import { useScenarioStore } from '@/stores/scenario'
import { useAgentBStore } from '@/stores/agentB'
import { isCustomCase } from '@/mocks/customCases'
import { USE_MOCK } from '@/api/client'
import type { AgentBWhatIfPatch } from '@/api/agentB'
import {
  RISK_KEYS,
  RISK_LABELS,
  type RiskKey,
  type RiskLevel,
  type RiskSnapshot,
  type RiskStatus,
  type ScenarioPatch,
} from '@/types/domain'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import RiskStatusTag from '@/components/RiskStatusTag.vue'
import ScenarioResultV2 from '@/components/ScenarioResultV2.vue'
import { formatSeqVisit } from '@/utils/format'

const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()
const scenarioStore = useScenarioStore()
const agentBStore = useAgentBStore()

const dbSnapshot = computed(
  () => !USE_MOCK && analysisStore.bundle?.meta?.modelVersion === 'postgres',
)
const usingAgent = computed(
  () => !USE_MOCK && !dbSnapshot.value && !isCustomCase(caseStore.caseId),
)
const includeOutcome = ref(false)
const lastPatch = ref<AgentBWhatIfPatch | null>(null)

const form = reactive<ScenarioPatch>({
  budgetStatus: 'unknown',
  decisionAttitude: 'unknown',
  competitorProgress: 'none',
  deadline: '',
  keyPersonChange: false,
})

const snapshot = computed(() => analysisStore.getSnapshot(caseStore.selectedSeq))
const localResult = computed(() => scenarioStore.result)

const baselineRows = computed(() => {
  if (!snapshot.value) return []
  return RISK_KEYS.map((key) => ({ key, risk: snapshot.value!.risks[key] }))
})

const meaningfulChanges = computed(() => {
  const keys: string[] = []
  if (form.budgetStatus && form.budgetStatus !== 'unknown') keys.push('budget')
  if (form.decisionAttitude && form.decisionAttitude !== 'unknown') keys.push('decision')
  if (form.competitorProgress && form.competitorProgress !== 'none') keys.push('competitor')
  if (form.deadline) keys.push('deadline')
  if (form.keyPersonChange) keys.push('person')
  return keys
})
const hasChanges = computed(() => meaningfulChanges.value.length > 0)

interface QuickPreset {
  label: string
  agentB: AgentBWhatIfPatch
  local: ScenarioPatch
}

const quickPresets: QuickPreset[] = [
  { label: '预算获批', agentB: 'budget_approved', local: { budgetStatus: 'approved' } },
  { label: '决策人支持', agentB: 'decision_maker_met', local: { decisionAttitude: 'supportive' } },
  { label: '竞品退出', agentB: 'competitor_exit', local: { competitorProgress: 'none' } },
  { label: '关键人变动', agentB: 'champion_transferred', local: { keyPersonChange: true } },
]

watch([() => caseStore.caseId, () => caseStore.selectedSeq], () => {
  scenarioStore.reset()
  agentBStore.clearWhatIf()
  lastPatch.value = null
  resetForm()
})

function resetForm(): void {
  form.budgetStatus = 'unknown'
  form.decisionAttitude = 'unknown'
  form.competitorProgress = 'none'
  form.deadline = ''
  form.keyPersonChange = false
}

function currentPatch(): ScenarioPatch {
  const patch: ScenarioPatch = {}
  if (form.budgetStatus && form.budgetStatus !== 'unknown') patch.budgetStatus = form.budgetStatus
  if (form.decisionAttitude && form.decisionAttitude !== 'unknown')
    patch.decisionAttitude = form.decisionAttitude
  if (form.competitorProgress && form.competitorProgress !== 'none')
    patch.competitorProgress = form.competitorProgress
  if (form.deadline) patch.deadline = form.deadline
  if (form.keyPersonChange) patch.keyPersonChange = true
  return patch
}

function riskChange(
  key: RiskKey,
  status: RiskStatus,
  level: RiskLevel,
  claim: string,
  gaps: string[],
): Record<string, unknown> {
  const base = snapshot.value?.risks[key]
  if (!base) return { status, level, claim, evidence: [{ quote: claim }], gaps }
  return { ...base, status, level, claim, evidence: [{ quote: claim }], gaps }
}

function buildCustomPatch(current: RiskSnapshot): AgentBWhatIfPatch {
  const changes: Record<string, unknown> = {}
  if (form.budgetStatus && form.budgetStatus !== 'unknown') {
    if (form.budgetStatus === 'approved') {
      changes.budget = riskChange('budget', 'absent', 'low', 'what-if：预算已获批', [])
    } else if (form.budgetStatus === 'rejected') {
      changes.budget = riskChange('budget', 'present', 'critical', 'what-if：预算被否决', [
        '替代预算来源',
      ])
    } else {
      changes.budget = riskChange(
        'budget',
        'uncertain',
        'medium',
        'what-if：预算仍未确定',
        current.risks.budget.gaps,
      )
    }
  }
  if (form.decisionAttitude && form.decisionAttitude !== 'unknown') {
    if (form.decisionAttitude === 'supportive') {
      changes.decision_chain = riskChange(
        'decision_chain',
        'absent',
        'low',
        'what-if：关键决策人明确支持',
        [],
      )
    } else if (form.decisionAttitude === 'opposed') {
      changes.decision_chain = riskChange(
        'decision_chain',
        'present',
        'critical',
        'what-if：关键决策人明确反对',
        ['反对原因'],
      )
    } else {
      changes.decision_chain = riskChange(
        'decision_chain',
        'uncertain',
        'medium',
        'what-if：决策人态度中立',
        current.risks.decision_chain.gaps,
      )
    }
  }
  if (form.competitorProgress && form.competitorProgress !== 'none') {
    if (form.competitorProgress === 'piloting') {
      changes.competition = riskChange('competition', 'present', 'high', 'what-if：竞品进入试点', [
        '竞品试点范围',
      ])
    } else if (form.competitorProgress === 'shortlisted') {
      changes.competition = riskChange(
        'competition',
        'present',
        'critical',
        'what-if：竞品进入短名单',
        ['竞品报价'],
      )
    } else {
      changes.competition = riskChange(
        'competition',
        'uncertain',
        'medium',
        'what-if：竞品已接触',
        current.risks.competition.gaps,
      )
    }
  }
  if (form.deadline) {
    changes.timeline = riskChange(
      'timeline',
      'present',
      'high',
      `what-if：客户要求节点调整为 ${form.deadline}`,
      ['新节点前置条件'],
    )
  }
  if (form.keyPersonChange) {
    changes.relationship = riskChange(
      'relationship',
      'present',
      'high',
      'what-if：关键推动人发生变动',
      ['新负责人态度'],
    )
  }
  return { name: 'custom', changes }
}

function buildPatch(): AgentBWhatIfPatch | null {
  if (!snapshot.value) return null
  const keys = meaningfulChanges.value
  if (!keys.length) return null
  if (keys.length === 1) {
    const only = keys[0]
    if (only === 'budget') {
      if (form.budgetStatus === 'approved') return 'budget_approved'
      if (form.budgetStatus === 'rejected') return 'budget_frozen'
    }
    if (only === 'decision') {
      if (form.decisionAttitude === 'supportive') return 'decision_maker_met'
      if (form.decisionAttitude === 'opposed') return 'decision_path_blocked'
    }
    if (only === 'competitor' && form.competitorProgress === 'piloting') {
      return 'competitor_poc_started'
    }
    if (only === 'deadline') return 'deadline_extended'
    if (only === 'person') return 'champion_transferred'
  }
  return buildCustomPatch(snapshot.value)
}

async function run(): Promise<void> {
  if (!snapshot.value) return
  if (usingAgent.value) {
    const patch = buildPatch()
    if (!patch) return
    lastPatch.value = patch
    await agentBStore.runWhatIf(caseStore.caseId, snapshot.value, patch, includeOutcome.value)
    return
  }
  scenarioStore.setPatch(currentPatch())
  await scenarioStore.run(caseStore.caseId, snapshot.value)
}

async function applyPreset(item: QuickPreset): Promise<void> {
  if (!snapshot.value) return
  if (usingAgent.value) {
    lastPatch.value = item.agentB
    await agentBStore.runWhatIf(caseStore.caseId, snapshot.value, item.agentB, includeOutcome.value)
    return
  }
  scenarioStore.setPatch(item.local)
  await scenarioStore.run(caseStore.caseId, snapshot.value)
}

function retryWhatIf(): void {
  if (!snapshot.value || !lastPatch.value) return
  void agentBStore.runWhatIf(
    caseStore.caseId,
    snapshot.value,
    lastPatch.value,
    includeOutcome.value,
    {},
    true,
  )
}

function reset(): void {
  scenarioStore.reset()
  agentBStore.clearWhatIf()
  lastPatch.value = null
  resetForm()
}
</script>

<template>
  <div class="section-card">
    <div class="head-row">
      <div>
        <h2 class="card-title">情境复测</h2>
        <p class="muted small intro">
          只改变部分条件，重新执行风险与策略分析；明确显示“变了什么、没变什么”。
        </p>
      </div>
      <span class="tag-demo">{{
        usingAgent ? 'Agent B · what-if' : dbSnapshot ? '数据库快照复测' : 'Mock 复测（演示）'
      }}</span>
    </div>

    <div class="preset-row">
      <span class="muted small">快捷变体：</span>
      <el-button
        v-for="item in quickPresets"
        :key="item.label"
        size="small"
        @click="applyPreset(item)"
      >
        {{ item.label }}
      </el-button>
    </div>

    <div class="scenario-grid">
      <div class="baseline">
        <h3 class="panel-title">
          基线快照 · {{ formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit) }}
        </h3>
        <div class="baseline-list">
          <div v-for="row in baselineRows" :key="row.key" class="baseline-row">
            <span class="risk-name">{{ RISK_LABELS[row.key] }}</span>
            <span class="risk-tags">
              <RiskStatusTag :status="row.risk.status" />
              <RiskLevelTag :level="row.risk.level" />
            </span>
          </div>
        </div>
      </div>

      <div class="form-panel">
        <h3 class="panel-title">变体条件</h3>
        <div class="form-row">
          <span class="form-label">预算状态</span>
          <el-select v-model="form.budgetStatus" size="small">
            <el-option label="不变" value="unknown" />
            <el-option label="已获批" value="approved" />
            <el-option label="未确定" value="pending" />
            <el-option label="被否决" value="rejected" />
          </el-select>
        </div>
        <div class="form-row">
          <span class="form-label">决策人态度</span>
          <el-select v-model="form.decisionAttitude" size="small">
            <el-option label="不变" value="unknown" />
            <el-option label="支持" value="supportive" />
            <el-option label="中立" value="neutral" />
            <el-option label="反对" value="opposed" />
          </el-select>
        </div>
        <div class="form-row">
          <span class="form-label">竞品进展</span>
          <el-select v-model="form.competitorProgress" size="small">
            <el-option label="不变" value="none" />
            <el-option label="已接触" value="contacted" />
            <el-option label="试点中" value="piloting" />
            <el-option label="进入短名单" value="shortlisted" />
          </el-select>
        </div>
        <div class="form-row">
          <span class="form-label">时间节点</span>
          <el-date-picker
            v-model="form.deadline"
            type="date"
            size="small"
            value-format="YYYY-MM-DD"
            placeholder="不变"
            style="width: 100%"
          />
        </div>
        <div class="form-row">
          <span class="form-label">关键人变动</span>
          <el-switch v-model="form.keyPersonChange" size="small" />
        </div>
        <div v-if="usingAgent" class="form-row">
          <span class="form-label">对比结局</span>
          <el-switch v-model="includeOutcome" size="small" />
        </div>

        <div class="form-actions">
          <el-button
            type="primary"
            :loading="usingAgent ? agentBStore.whatIfStatus === 'loading' : scenarioStore.running"
            :disabled="!snapshot || (usingAgent && !hasChanges)"
            @click="run"
          >
            运行复测
          </el-button>
          <el-button @click="reset">重置</el-button>
        </div>
        <div v-if="usingAgent && agentBStore.whatIfError" class="scenario-error">
          {{ agentBStore.whatIfError }}
        </div>
        <div v-else-if="!usingAgent && scenarioStore.error" class="scenario-error">
          {{ scenarioStore.error }}
        </div>
      </div>
    </div>

    <ScenarioResultV2
      v-if="usingAgent"
      :result="agentBStore.whatIf"
      :loading="agentBStore.whatIfStatus === 'loading'"
      :error="agentBStore.whatIfError"
      :include-outcome="includeOutcome"
      @retry="retryWhatIf"
    />

    <template v-else>
      <div v-if="localResult" class="result">
        <div class="result-head">
          <h3 class="panel-title">复测结果</h3>
          <span class="chip">{{ localResult.diff.summary }}</span>
        </div>

        <div class="outcome-row">
          <span class="muted small">结局预测</span>
          <span class="outcome-pill">{{ localResult.diff.outcomeBefore ?? '—' }}</span>
          <span class="arrow">→</span>
          <span class="outcome-pill after">{{ localResult.diff.outcomeAfter ?? '—' }}</span>
          <span class="muted small">{{ localResult.diff.strategyNote }}</span>
        </div>

        <div class="diff-grid">
          <div class="diff-col">
            <div class="diff-title changed">
              变化的风险（{{ localResult.diff.changed.length }}）
            </div>
            <div v-if="localResult.diff.changed.length" class="diff-list">
              <div v-for="item in localResult.diff.changed" :key="item.key" class="diff-item">
                <div class="diff-item-head">
                  <b>{{ RISK_LABELS[item.key] }}</b>
                  <span class="small">
                    {{ item.before.status }}/{{ item.before.level }} → {{ item.after.status }}/{{
                      item.after.level
                    }}
                  </span>
                </div>
                <div class="muted small">{{ item.reason }}</div>
              </div>
            </div>
            <div v-else class="muted small">没有风险状态变化。</div>
          </div>

          <div class="diff-col">
            <div class="diff-title unchanged">
              未变化的风险（{{ localResult.diff.unchanged.length }}）
            </div>
            <div class="unchanged-list">
              <div
                v-for="item in localResult.diff.unchanged"
                :key="item.key"
                class="unchanged-item"
              >
                <span>{{ RISK_LABELS[item.key] }}</span>
                <span class="risk-tags">
                  <RiskStatusTag :status="item.state.status" />
                  <RiskLevelTag :level="item.state.level" />
                </span>
              </div>
            </div>
          </div>
        </div>

        <p class="disclaimer">变体为模拟条件，不代表真实结果；未变化的风险保留基线结论。</p>
      </div>

      <div v-else class="empty-box">
        <strong>尚未运行复测</strong>
        <span>选择变体条件或点击快捷变体，查看风险与结局如何变化。</span>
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

.preset-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.scenario-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 14px;
  align-items: start;
}

.baseline,
.form-panel {
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fbfcff;
}

.panel-title {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 650;
}

.baseline-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.baseline-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--border);
}

.baseline-row:last-child {
  border-bottom: none;
}

.risk-name {
  font-size: 13px;
}

.risk-tags {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
}

.form-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 9px;
}

.form-label {
  width: 82px;
  flex-shrink: 0;
  color: var(--text-secondary);
  font-size: 12px;
}

.form-actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}

.scenario-error {
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  background: #fdf2f3;
  color: #8f1d24;
  font-size: 12px;
}

.result {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}

.result-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.outcome-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 8px 0 14px;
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

.disclaimer {
  margin: 12px 0 0;
  color: var(--text-muted);
  font-size: 11px;
}

@media (max-width: 820px) {
  .scenario-grid,
  .diff-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
