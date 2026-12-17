<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Clock } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import {
  RISK_KEYS,
  RISK_LABELS,
  type EvidenceItem,
  type FeatureRecord,
  type RiskKey,
} from '@/types/domain'
import ChangeValueView from '@/components/ChangeValueView.vue'
import EvidenceIntegrityBadge from '@/components/EvidenceIntegrityBadge.vue'
import { resolveEvidenceIntegrity } from '@/utils/evidence'
import { formatDate, formatSeqVisit } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()

const selectedSeq = ref(0)

const visits = computed(() =>
  caseStore.features
    .filter((feature) => feature.seq <= caseStore.selectedSeq)
    .slice()
    .reverse(),
)

const selected = computed(() => visits.value.find((item) => item.seq === selectedSeq.value))

const relatedRisks = computed(() => {
  const snapshot = analysisStore.getSnapshot(caseStore.selectedSeq)
  if (!snapshot) return [] as { key: RiskKey; count: number }[]
  return RISK_KEYS.map((key) => ({
    key,
    count: snapshot.risks[key].evidence.filter((item) => item.seq === selectedSeq.value).length,
  })).filter((item) => item.count > 0)
})

function syncFromRoute(): void {
  const record = Number(route.query.record)
  if (Number.isFinite(record) && record > 0) {
    selectedSeq.value = record
    return
  }
  selectedSeq.value = visits.value[0]?.seq ?? 0
}

watch(
  () => route.query.record,
  () => syncFromRoute(),
  { immediate: true },
)

watch(
  () => caseStore.selectedSeq,
  () => syncFromRoute(),
)

function selectVisit(seq: number): void {
  selectedSeq.value = seq
  router.replace({ query: { ...route.query, record: String(seq) } })
}

function snippet(feature: FeatureRecord): string {
  const first = feature.changes[0]
  if (!first) return feature.new_facts[0] ?? '—'
  return `${first.label}：${first.new === null ? '首次出现' : typeof first.new === 'string' ? first.new : '已更新'}`
}

function integrityFor(item: EvidenceItem) {
  return resolveEvidenceIntegrity(caseStore.features, caseStore.selectedSeq, item)
}

function openRisk(key: RiskKey): void {
  router.push({
    path: `/opportunities/${caseStore.caseId}/risks`,
    query: { at: String(caseStore.selectedSeq), risk: key },
  })
}

function openTimeline(seq: number): void {
  router.push({
    path: `/opportunities/${caseStore.caseId}/timeline`,
    query: { at: String(seq) },
  })
}
</script>

<template>
  <div class="two-col">
    <div class="section-card">
      <h2 class="card-title">查看证据</h2>
      <p class="muted small intro">
        从截至{{
          formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit)
        }}的记录中查看原始信息，定位风险判断依据。
      </p>

      <div class="visit-list">
        <button
          v-for="visit in visits"
          :key="visit.seq"
          type="button"
          class="visit-item"
          :class="{ active: visit.seq === selectedSeq }"
          @click="selectVisit(visit.seq)"
        >
          <span class="visit-seq">{{ formatSeqVisit(visit.seq, visit.after_visit) }}</span>
          <span class="visit-date">{{ formatDate(visit.date) }}</span>
          <span class="visit-snippet">{{ snippet(visit) }}</span>
          <span class="visit-arrow">›</span>
        </button>
      </div>

      <div v-if="!visits.length" class="empty-box">
        <strong>暂无可查看的跟进记录</strong>
        <span>请调整右上角的“截至”范围</span>
      </div>
    </div>

    <div class="section-card evidence-panel">
      <template v-if="selected">
        <div class="panel-head">
          <div>
            <h3 class="panel-title">
              {{ formatSeqVisit(selected.seq, selected.after_visit) }} · 证据详情
            </h3>
            <p class="muted small">
              {{ formatDate(selected.date) }} · {{ selected.stage_after }} · 距上次变化
              {{ selected.cadence.days_since_last_change }} 天
            </p>
          </div>
          <el-button size="small" :icon="Clock" @click="openTimeline(selected.seq)"
            >时间线</el-button
          >
        </div>

        <div v-if="relatedRisks.length" class="related">
          <span class="muted small">关联风险：</span>
          <button
            v-for="item in relatedRisks"
            :key="item.key"
            type="button"
            class="chip related-chip"
            @click="openRisk(item.key)"
          >
            {{ RISK_LABELS[item.key] }} · {{ item.count }}
          </button>
        </div>

        <div class="change-list">
          <div
            v-for="(change, index) in selected.changes"
            :key="`${change.field}-${index}`"
            class="change-item"
          >
            <div class="change-head">
              <span class="change-label">{{ change.label }}</span>
              <span class="chip">{{ change.field }}</span>
            </div>
            <div class="change-value">
              <ChangeValueView :value="change.old" />
              <span class="arrow">→</span>
              <ChangeValueView :value="change.new" />
            </div>
            <blockquote v-if="change.evidence" class="quote">{{ change.evidence }}</blockquote>
          </div>
        </div>

        <div class="panel-foot">
          <span class="muted small">当前记录证据校验</span>
          <EvidenceIntegrityBadge
            :integrity="
              integrityFor({
                seq: selected.seq,
                field: selected.changes[0]?.field,
                quote: selected.changes[0]?.evidence ?? '',
              })
            "
          />
        </div>
      </template>

      <div v-else class="empty-box">
        <strong>点击左侧跟进记录</strong>
        <span>查看原始变化与证据原文</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.intro {
  margin: -6px 0 14px;
}

.visit-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 620px;
  overflow: auto;
  padding-right: 4px;
}

.visit-item {
  display: grid;
  grid-template-columns: 72px 76px minmax(0, 1fr) 12px;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 10px 10px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: #fafbff;
  color: var(--text-primary);
  text-align: left;
  cursor: pointer;
  transition:
    background 0.15s ease,
    border-color 0.15s ease;
}

.visit-item:hover {
  background: #f6f4ff;
}

.visit-item.active {
  border-color: rgba(108, 91, 246, 0.35);
  background: var(--brand-weak);
}

.visit-seq {
  color: var(--brand-deep);
  font-size: 12px;
  font-weight: 600;
}

.visit-date {
  color: var(--text-muted);
  font-size: 11px;
}

.visit-snippet {
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.visit-arrow {
  color: var(--text-muted);
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.panel-title {
  margin: 0 0 2px;
  font-size: 16px;
}

.related {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.related-chip {
  border: 1px solid rgba(108, 91, 246, 0.25);
  color: var(--brand-deep);
  background: var(--brand-weak);
  cursor: pointer;
}

.change-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
  max-height: 470px;
  overflow: auto;
  padding-right: 4px;
}

.change-item {
  padding-bottom: 12px;
  border-bottom: 1px dashed var(--border);
}

.change-item:last-child {
  border-bottom: none;
}

.change-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 5px;
}

.change-label {
  font-size: 13px;
  font-weight: 600;
}

.change-value {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 7px;
  color: var(--text-secondary);
  font-size: 12px;
}

.arrow {
  color: var(--text-muted);
}

.quote {
  font-size: 12px;
}

.panel-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 14px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
}
</style>
