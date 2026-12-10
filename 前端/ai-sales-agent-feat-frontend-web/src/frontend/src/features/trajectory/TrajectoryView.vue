<script setup lang="ts">
import { computed } from 'vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import { RISK_KEYS, RISK_LABELS, type RiskKey, type RiskSnapshot } from '@/types/domain'
import { formatSeqVisit } from '@/utils/format'

const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()

const snapshots = computed(() =>
  (analysisStore.bundle?.risks ?? []).filter((item) => item.seq <= caseStore.selectedSeq),
)

const firstPresent = computed(() => {
  const result: Partial<Record<RiskKey, number>> = {}
  for (const key of RISK_KEYS) {
    const found = snapshots.value.find((item) => item.risks[key].status === 'present')
    if (found) result[key] = found.seq
  }
  return result
})

function cellClass(key: RiskKey, snapshot: RiskSnapshot): string {
  const risk = snapshot.risks[key]
  if (risk.status === 'uncertain') return 'uncertain'
  if (risk.status === 'absent') return 'absent'
  return `present-${risk.level}`
}

function cellTitle(key: RiskKey, snapshot: RiskSnapshot): string {
  const risk = snapshot.risks[key]
  return `${formatSeqVisit(snapshot.seq, caseStore.afterVisitOf(snapshot.seq))} · ${RISK_LABELS[key]}：${risk.status} / ${risk.level}（等级参考）`
}

function selectSeq(seq: number): void {
  caseStore.setSeq(seq)
}
</script>

<template>
  <div class="section-card">
    <div class="head-row">
      <div>
        <h2 class="card-title">风险轨迹</h2>
        <p class="muted small intro">
          五类风险随拜访推进的变化；深色表示更高等级（仅供参考），点击任意列可切换当前快照。
        </p>
      </div>
      <span class="chip"
        >截至{{ formatSeqVisit(caseStore.selectedSeq, caseStore.selectedAfterVisit) }}</span
      >
    </div>

    <div v-if="snapshots.length" class="heatmap-wrap">
      <div
        class="heatmap"
        :style="{
          gridTemplateColumns: `96px repeat(${snapshots.length}, minmax(9px, 1fr))`,
          minWidth: `${96 + snapshots.length * 11}px`,
        }"
      >
        <div class="corner">风险 / 次数</div>
        <div
          v-for="snapshot in snapshots"
          :key="`h-${snapshot.seq}`"
          class="col-head"
          :class="{ current: snapshot.seq === caseStore.selectedSeq }"
        >
          {{ snapshot.seq % 5 === 0 || snapshot.seq === 1 ? snapshot.seq : '' }}
        </div>

        <template v-for="key in RISK_KEYS" :key="key">
          <div class="row-head">
            <span>{{ RISK_LABELS[key] }}</span>
            <span v-if="firstPresent[key]" class="first-chip">首次 #{{ firstPresent[key] }}</span>
          </div>
          <button
            v-for="snapshot in snapshots"
            :key="`${key}-${snapshot.seq}`"
            type="button"
            class="cell"
            :class="[cellClass(key, snapshot), { current: snapshot.seq === caseStore.selectedSeq }]"
            :title="cellTitle(key, snapshot)"
            @click="selectSeq(snapshot.seq)"
          ></button>
        </template>
      </div>
    </div>

    <div v-else class="empty-box">
      <strong>暂无轨迹数据</strong>
      <span>请先加载案例并生成分析结果。</span>
    </div>

    <div class="legend">
      <span class="legend-item"><i class="swatch absent"></i>无风险</span>
      <span class="legend-item"><i class="swatch uncertain"></i>待确认</span>
      <span class="legend-item"><i class="swatch present-low"></i>低</span>
      <span class="legend-item"><i class="swatch present-medium"></i>中</span>
      <span class="legend-item"><i class="swatch present-high"></i>高</span>
      <span class="legend-item"><i class="swatch present-critical"></i>极高</span>
    </div>

    <div class="summary">
      <span class="muted small">首次出现有风险：</span>
      <span v-for="key in RISK_KEYS" :key="key" class="chip">
        {{ RISK_LABELS[key] }}：{{ firstPresent[key] ? `#${firstPresent[key]}` : '未出现' }}
      </span>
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

.heatmap-wrap {
  overflow-x: auto;
  padding-bottom: 6px;
}

.heatmap {
  display: grid;
  gap: 2px;
}

.corner,
.col-head,
.row-head {
  font-size: 10px;
  color: var(--text-muted);
}

.corner {
  display: flex;
  align-items: center;
  padding-right: 4px;
}

.col-head {
  height: 16px;
  text-align: center;
  line-height: 16px;
}

.col-head.current {
  color: var(--brand-deep);
  font-weight: 700;
}

.row-head {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 1px;
  padding: 2px 4px 2px 0;
  color: var(--text-secondary);
  font-size: 11px;
  white-space: nowrap;
}

.first-chip {
  color: var(--text-muted);
  font-size: 9px;
}

.cell {
  height: 20px;
  padding: 0;
  border: 0;
  border-radius: 2px;
  cursor: pointer;
  transition: transform 0.1s ease;
}

.cell:hover {
  transform: scaleY(1.15);
}

.absent {
  background: #eef2f7;
}

.uncertain {
  background: #d9dde8;
}

.present-low {
  background: #cdeedd;
}

.present-medium {
  background: #ffe2b0;
}

.present-high {
  background: #f8b4b8;
}

.present-critical {
  background: #b4232a;
}

.cell.current {
  outline: 1px solid var(--brand);
  outline-offset: 1px;
}

.legend {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 12px;
  color: var(--text-secondary);
  font-size: 11px;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.swatch {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}

.summary {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
}
</style>
