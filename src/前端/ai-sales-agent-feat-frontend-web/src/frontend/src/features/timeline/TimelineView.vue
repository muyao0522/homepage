<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { Download } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import { useStrategyStore } from '@/stores/strategy'
import { RISK_KEYS, RISK_LABELS } from '@/types/domain'
import { buildReportMarkdown, downloadText } from '@/utils/export'
import { formatSeqVisit } from '@/utils/format'
import ChangeValueView from '@/components/ChangeValueView.vue'
import StageBadge from '@/components/StageBadge.vue'

const router = useRouter()
const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()
const strategyStore = useStrategyStore()

const visits = computed(() =>
  caseStore.features
    .filter((feature) => feature.seq <= caseStore.selectedSeq)
    .slice()
    .reverse(),
)

const snapshot = computed(() => analysisStore.getSnapshot(caseStore.selectedSeq))

const presentRisks = computed(() => {
  if (!snapshot.value) return []
  return RISK_KEYS.filter((key) => snapshot.value?.risks[key].status === 'present').map((key) => ({
    key,
    risk: snapshot.value!.risks[key],
  }))
})

function selectSeq(seq: number): void {
  caseStore.setSeq(seq)
  router.replace({ query: { ...router.currentRoute.value.query, at: String(seq) } })
}

async function downloadReport(): Promise<void> {
  if (!analysisStore.bundle || !snapshot.value) return
  const topRisk =
    RISK_KEYS.find((key) => snapshot.value!.risks[key].status === 'present') ?? 'budget'
  const strategies =
    (await strategyStore.load(caseStore.caseId, snapshot.value, topRisk)) ?? undefined
  downloadText(
    `${caseStore.caseId}_第${caseStore.selectedSeq}次_阶段分析.md`,
    buildReportMarkdown(analysisStore.bundle, snapshot.value, strategies),
    'text/markdown;charset=utf-8',
  )
}
</script>

<template>
  <div class="two-col">
    <div class="section-card">
      <h2 class="card-title">跟进时间线</h2>
      <p class="muted small intro">
        按时间倒序展开截至{{
          formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit)
        }}的跟进记录；点击节点可切换分析快照。
      </p>

      <div class="timeline">
        <button
          v-for="visit in visits"
          :key="visit.seq"
          type="button"
          class="timeline-item"
          :class="{ active: visit.seq === caseStore.selectedSeq }"
          @click="selectSeq(visit.seq)"
        >
          <div class="timeline-marker">
            <span class="timeline-dot"></span>
            <span class="timeline-line"></span>
          </div>
          <div class="timeline-body">
            <div class="timeline-head">
              <span class="timeline-seq">{{ formatSeqVisit(visit.seq, visit.after_visit) }}</span>
              <span class="muted small">{{ visit.date }}</span>
              <StageBadge :stage="visit.stage_after" />
              <span v-if="visit.stage_changed" class="chip">阶段变化</span>
            </div>

            <div class="change-list">
              <div
                v-for="(change, index) in visit.changes"
                :key="`${change.field}-${index}`"
                class="change-row"
              >
                <span class="change-label">{{ change.label }}</span>
                <span class="change-values">
                  <ChangeValueView :value="change.old" />
                  <span class="arrow">→</span>
                  <ChangeValueView :value="change.new" />
                </span>
              </div>
            </div>

            <div v-if="visit.new_facts.length" class="facts">
              <span v-for="fact in visit.new_facts" :key="fact" class="chip">{{ fact }}</span>
            </div>

            <div class="cadence muted small">
              距上次变化 {{ visit.cadence.days_since_last_change }} 天 · 距首次
              {{ visit.cadence.days_since_first }} 天 · 本次变化
              {{ visit.cadence.changes_count }} 项
            </div>
          </div>
        </button>
      </div>
    </div>

    <div class="side-stack">
      <div class="section-card">
        <h3 class="panel-title">
          截至{{ formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit) }}的分析结论
        </h3>
        <div class="conclusion-row">
          <span class="muted small">当前阶段</span>
          <StageBadge :stage="snapshot?.context.stage ?? '—'" />
        </div>
        <div class="conclusion-row">
          <span class="muted small">风险概况</span>
          <span class="small">有风险 {{ presentRisks.length }} 类</span>
        </div>
        <div v-if="presentRisks.length" class="risk-list">
          <div v-for="item in presentRisks" :key="item.key" class="risk-row">
            <span>{{ RISK_LABELS[item.key] }}</span>
            <span class="chip">{{ item.risk.level }}</span>
          </div>
        </div>
        <div v-else class="muted small">当前快照没有标记为 present 的风险，仍需关注待确认项。</div>

        <el-button class="report-btn" :icon="Download" @click="downloadReport">
          生成阶段分析报告
        </el-button>
      </div>

      <div class="section-card">
        <h3 class="panel-title">阅读提示</h3>
        <ul class="tips">
          <li>风险判断只使用当前前缀内的资料，不能读取未来记录。</li>
          <li>证据引用必须能在当前前缀的原文中找到。</li>
          <li>阶段变化不等于风险解除，关系好与风险高可以同时成立。</li>
        </ul>
      </div>
    </div>
  </div>
</template>

<style scoped>
.intro {
  margin: -6px 0 14px;
}

.timeline {
  display: flex;
  flex-direction: column;
}

.timeline-item {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr);
  gap: 10px;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.timeline-marker {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.timeline-dot {
  width: 10px;
  height: 10px;
  margin-top: 7px;
  border-radius: 50%;
  border: 2px solid var(--border-strong);
  background: #fff;
}

.timeline-line {
  flex: 1;
  width: 2px;
  min-height: 18px;
  background: var(--border);
}

.timeline-item.active .timeline-dot {
  border-color: var(--brand);
  background: var(--brand);
  box-shadow: 0 0 0 4px rgba(108, 91, 246, 0.14);
}

.timeline-body {
  margin-bottom: 8px;
  padding: 10px 12px;
  border: 1px solid transparent;
  border-radius: 8px;
  transition:
    background 0.15s ease,
    border-color 0.15s ease;
}

.timeline-item:hover .timeline-body {
  background: #faf9ff;
}

.timeline-item.active .timeline-body {
  border-color: rgba(108, 91, 246, 0.3);
  background: var(--brand-weak);
}

.timeline-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}

.timeline-seq {
  color: var(--brand-deep);
  font-size: 13px;
  font-weight: 600;
}

.change-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.change-row {
  display: flex;
  gap: 8px;
  font-size: 12px;
}

.change-label {
  flex-shrink: 0;
  color: var(--text-secondary);
}

.change-values {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  flex-wrap: wrap;
  color: var(--text-primary);
}

.arrow {
  color: var(--text-muted);
}

.facts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 6px;
}

.cadence {
  margin-top: 6px;
}

.side-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.panel-title {
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 650;
}

.conclusion-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 0;
}

.risk-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 6px;
}

.risk-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 0;
  font-size: 12px;
}

.report-btn {
  width: 100%;
  margin-top: 14px;
}

.tips {
  margin: 0;
  padding-left: 18px;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.8;
}
</style>
