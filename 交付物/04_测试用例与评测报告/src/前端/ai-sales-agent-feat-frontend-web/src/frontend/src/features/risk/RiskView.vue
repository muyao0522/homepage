<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import {
  RISK_KEYS,
  RISK_LABELS,
  RISK_QUESTIONS,
  type RiskKey,
  type RiskStatus,
} from '@/types/domain'
import RiskStatusTag from '@/components/RiskStatusTag.vue'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import EvidenceIntegrityBadge from '@/components/EvidenceIntegrityBadge.vue'
import { resolveEvidenceIntegrity } from '@/utils/evidence'
import { formatSeqVisit } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()

const snapshot = computed(() => analysisStore.getSnapshot(caseStore.selectedSeq))

const selectedKey = computed<RiskKey>(() => {
  const fromQuery = route.query.risk
  if (typeof fromQuery === 'string' && RISK_KEYS.includes(fromQuery as RiskKey)) {
    return fromQuery as RiskKey
  }
  const present = RISK_KEYS.find((key) => snapshot.value?.risks[key].status === 'present')
  return present ?? 'budget'
})

const selectedRisk = computed(() => snapshot.value?.risks[selectedKey.value])

const counts = computed(() => {
  const result: Record<RiskStatus, number> = { present: 0, uncertain: 0, absent: 0 }
  for (const key of RISK_KEYS) {
    const status = snapshot.value?.risks[key].status
    if (status) result[status] += 1
  }
  return result
})

const highCount = computed(() => {
  if (!snapshot.value) return 0
  return RISK_KEYS.filter((key) => {
    const risk = snapshot.value!.risks[key]
    return risk.status === 'present' && (risk.level === 'high' || risk.level === 'critical')
  }).length
})

function selectRisk(key: RiskKey): void {
  router.replace({ query: { ...route.query, risk: key } })
}

function openEvidence(seq: number): void {
  router.push({
    path: `/opportunities/${caseStore.caseId}/evidence`,
    query: { at: String(caseStore.selectedSeq), record: String(seq) },
  })
}

function integrityFor(seq: number, field: string | undefined, quote: string) {
  return resolveEvidenceIntegrity(caseStore.features, caseStore.selectedSeq, { seq, field, quote })
}
</script>

<template>
  <div class="section-card">
    <h2 class="card-title">五类风险</h2>
    <p class="muted small intro">
      从预算、决策链、竞争、时间进度、客户关系五个维度评估当前快照；无资料时显示“待确认”。
    </p>

    <div class="summary-row">
      <span class="summary-item"
        >截至{{ formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit) }}</span
      >
      <span class="summary-item present">有风险 {{ counts.present }}</span>
      <span class="summary-item uncertain">待确认 {{ counts.uncertain }}</span>
      <span class="summary-item absent">无风险 {{ counts.absent }}</span>
      <span class="summary-item high">高/极高（参考） {{ highCount }}</span>
    </div>

    <div v-if="snapshot" class="risk-layout">
      <div class="risk-nav">
        <button
          v-for="key in RISK_KEYS"
          :key="key"
          type="button"
          class="risk-nav-item"
          :class="{
            active: key === selectedKey,
            muted: snapshot.risks[key].status === 'absent',
          }"
          @click="selectRisk(key)"
        >
          <span class="risk-nav-label">{{ RISK_LABELS[key] }}</span>
          <span class="risk-nav-tags">
            <RiskStatusTag :status="snapshot.risks[key].status" />
            <RiskLevelTag :level="snapshot.risks[key].level" />
          </span>
        </button>
      </div>

      <div v-if="selectedRisk" class="risk-detail">
        <div class="detail-head">
          <div>
            <div class="detail-title">
              {{ RISK_LABELS[selectedKey] }}风险
              <RiskStatusTag :status="selectedRisk.status" />
              <RiskLevelTag :level="selectedRisk.level" />
              <span class="level-hint">参考</span>
            </div>
            <p class="muted small question">{{ RISK_QUESTIONS[selectedKey] }}</p>
          </div>
          <span class="chip">证据 {{ selectedRisk.evidence.length }} 条</span>
        </div>

        <div class="block">
          <div class="block-title">现状判断</div>
          <p class="claim">{{ selectedRisk.claim || '模型未提供结论' }}</p>
          <div v-if="selectedRisk.confidence !== undefined" class="muted small">
            模型置信度：{{ Math.round(selectedRisk.confidence * 100) }}%
          </div>
        </div>

        <div class="block">
          <div class="block-title">证据情况</div>
          <div v-if="selectedRisk.evidence.length" class="evidence-list">
            <button
              v-for="(item, index) in selectedRisk.evidence"
              :key="`${item.seq}-${index}`"
              type="button"
              class="evidence-item"
              @click="openEvidence(item.seq)"
            >
              <div class="evidence-meta">
                <span class="evidence-seq">{{
                  formatSeqVisit(item.seq, caseStore.afterVisitOf(item.seq))
                }}</span>
                <span class="chip">{{ item.field ?? '未标注字段' }}</span>
                <EvidenceIntegrityBadge
                  :integrity="integrityFor(item.seq, item.field, item.quote)"
                />
              </div>
              <blockquote class="quote">{{ item.quote }}</blockquote>
            </button>
          </div>
          <div v-else class="empty-inline">
            {{
              selectedRisk.status === 'present'
                ? '⚠ 该风险标记为有风险，但没有可定位证据。'
                : '当前没有可引用证据。'
            }}
          </div>
        </div>

        <div class="block">
          <div class="block-title">信息缺口</div>
          <div v-if="selectedRisk.gaps.length" class="gap-list">
            <label v-for="gap in selectedRisk.gaps" :key="gap" class="gap-item">
              <input type="checkbox" disabled />
              <span>{{ gap }}</span>
            </label>
          </div>
          <div v-else class="muted small">无需补充的关键缺口。</div>
        </div>

        <div class="detail-foot">
          <el-button
            type="primary"
            plain
            @click="openEvidence(selectedRisk.evidence[0]?.seq ?? caseStore.selectedSeq)"
          >
            查看相关证据
          </el-button>
          <span class="muted small">点击证据可定位到对应跟进记录并校验原文。</span>
        </div>
      </div>
    </div>

    <div v-else class="empty-box">
      <strong>暂无可展示的风险快照</strong>
      <span>请先加载案例并生成分析结果。</span>
    </div>
  </div>
</template>

<style scoped>
.intro {
  margin: -6px 0 14px;
}

.summary-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.summary-item {
  padding: 3px 10px;
  border-radius: 999px;
  background: #f2f4f8;
  color: var(--text-secondary);
  font-size: 12px;
}

.summary-item.present {
  color: #b4232a;
  background: #fdecee;
}

.summary-item.uncertain {
  color: #626a7d;
  background: #eef0f5;
}

.summary-item.absent {
  color: #1c7c55;
  background: #e9f8f1;
}

.summary-item.high {
  color: #8f1d24;
  background: #fbe1e3;
}

.risk-layout {
  display: grid;
  grid-template-columns: 178px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.risk-nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px;
  border-radius: 10px;
  background: #fafbff;
  border: 1px solid var(--border);
}

.risk-nav-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 9px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;
}

.risk-nav-item:hover {
  background: #f4f2ff;
}

.risk-nav-item.active {
  background: var(--brand-weak);
}

.risk-nav-item.muted {
  opacity: 0.72;
}

.risk-nav-label {
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 600;
}

.risk-nav-tags {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.risk-detail {
  padding: 16px 18px;
  border: 1px solid var(--border);
  border-radius: 10px;
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px dashed var(--border);
}

.detail-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 18px;
  font-weight: 650;
}

.level-hint {
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 500;
}

.question {
  margin: 4px 0 0;
}

.block {
  padding: 14px 0;
  border-bottom: 1px dashed var(--border);
}

.block:last-of-type {
  border-bottom: none;
}

.block-title {
  margin-bottom: 7px;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.3px;
}

.claim {
  margin: 0;
  font-size: 14px;
  line-height: 1.7;
}

.evidence-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.evidence-item {
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.evidence-item:hover {
  border-color: rgba(108, 91, 246, 0.4);
  box-shadow: 0 3px 10px rgba(108, 91, 246, 0.08);
}

.evidence-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.evidence-seq {
  color: var(--brand-deep);
  font-size: 12px;
  font-weight: 600;
}

.empty-inline {
  padding: 10px 12px;
  border-radius: 8px;
  background: #fff8ec;
  color: #a26100;
  font-size: 12px;
}

.gap-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.gap-item {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary);
  font-size: 13px;
}

.detail-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 14px;
}

@media (max-width: 760px) {
  .risk-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .risk-nav {
    flex-direction: row;
    flex-wrap: wrap;
  }
}
</style>
