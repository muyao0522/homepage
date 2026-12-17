<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Clock,
  Compass,
  DataLine,
  Document,
  Download,
  Refresh,
  TrendCharts,
  Warning,
  ArrowDown,
} from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import { useScenarioStore } from '@/stores/scenario'
import { useModelStore } from '@/stores/model'
import { deleteCustomCase, updateCustomCaseMeta } from '@/mocks/customCases'
import { canSubmitDemoVisit, isDatabaseCase, isSavedCase } from '@/api/savedVisits'
import { RISK_KEYS, RISK_LABELS, type RiskKey } from '@/types/domain'
import SeqCutoffControl from '@/components/SeqCutoffControl.vue'
import StageBadge from '@/components/StageBadge.vue'
import StageStepper from '@/components/StageStepper.vue'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import RiskStatusTag from '@/components/RiskStatusTag.vue'
import ExportDialog from '@/components/ExportDialog.vue'
import SavedAnalysis from '@/features/outcome/SavedAnalysis.vue'

const route = useRoute()
const router = useRouter()
const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()
const scenarioStore = useScenarioStore()
const modelStore = useModelStore()

const exportOpen = ref(false)
const editOpen = ref(false)
const editName = ref('')
const editCustomer = ref('')

const caseId = computed(() => String(route.params.caseId ?? ''))
const savedCase = computed(() => isDatabaseCase(caseId.value))
const summary = computed(() => caseStore.currentSummary)
const snapshot = computed(() => analysisStore.getSnapshot(caseStore.selectedSeq))
const currentStage = computed(
  () => snapshot.value?.context.stage ?? summary.value?.latestStage ?? '需求确认',
)

// 后端 level 当前为占位实现：关键阻碍按状态优先与固定风险顺序选取，不按 level 排序。
const topRisk = computed(() => {
  if (!snapshot.value) return undefined
  const candidates = RISK_KEYS.map((key) => ({ key, entry: snapshot.value!.risks[key] }))
  return (
    candidates.find((item) => item.entry.status === 'present') ??
    candidates.find((item) => item.entry.status === 'uncertain')
  )
})

const uncertainCount = computed(() => {
  if (!snapshot.value) return 0
  return RISK_KEYS.filter((key) => snapshot.value?.risks[key].status === 'uncertain').length
})

const navItems = [
  { path: 'evidence', label: '查看证据', icon: Document },
  { path: 'risks', label: '五类风险', icon: Warning },
  { path: 'strategy', label: '策略对比', icon: Compass },
  { path: 'scenario', label: '情境复测', icon: Refresh },
  { path: 'timeline', label: '跟进时间线', icon: Clock },
  { path: 'outcome', label: '结局预测', icon: TrendCharts },
  { path: 'trajectory', label: '风险轨迹', icon: DataLine },
]

function navTo(path: string): void {
  router.push({
    path: `/opportunities/${caseId.value}/${path}`,
    query: { at: String(caseStore.selectedSeq) },
  })
}

function isNavActive(path: string): boolean {
  return route.path.endsWith(`/${path}`)
}

async function loadCase(id: string): Promise<void> {
  if (!id) return
  const at = Number(route.query.at)
  await caseStore.loadCase(id, Number.isFinite(at) && at > 0 ? at : undefined)
  if (caseStore.error) return
  analysisStore.reset()
  scenarioStore.reset()
  await analysisStore.load(id, caseStore.features)
}

watch(
  () => caseId.value,
  (id) => {
    void loadCase(id)
  },
  { immediate: true },
)

watch(
  () => route.query.at,
  (value) => {
    const seq = Number(value)
    if (Number.isFinite(seq) && seq > 0 && seq !== caseStore.selectedSeq) {
      caseStore.setSeq(seq)
    }
  },
)

watch(
  () => caseStore.selectedSeq,
  (seq) => {
    if (!seq) return
    // 切案例时 selectedSeq 会先变化；等路由参数同步后再写 URL，避免覆盖新案例的 push。
    if (String(route.params.caseId ?? '') !== caseStore.caseId) return
    scenarioStore.reset()
    if (Number(route.query.at) !== seq) {
      router.replace({ query: { ...route.query, at: String(seq) } })
    }
  },
)

function onSeqChange(seq: number): void {
  caseStore.setSeq(seq)
}

function rerun(): void {
  analysisStore.reset()
  void analysisStore.run(caseId.value, caseStore.features)
}

function openRisk(key: RiskKey): void {
  router.push({
    path: `/opportunities/${caseId.value}/risks`,
    query: { at: String(caseStore.selectedSeq), risk: key },
  })
}

function openEditCase(): void {
  if (!summary.value?.isCustom) return
  editName.value = summary.value.displayName ?? ''
  editCustomer.value = summary.value.customer ?? ''
  editOpen.value = true
}

async function saveEditCase(): Promise<void> {
  if (!summary.value?.isCustom) return
  updateCustomCaseMeta(caseId.value, {
    displayName: editName.value,
    customer: editCustomer.value,
  })
  await caseStore.loadCases(true)
  editOpen.value = false
}

async function deleteCase(): Promise<void> {
  if (!summary.value?.isCustom) return
  const ok = window.confirm(`确定删除商机「${summary.value.displayName ?? caseId.value}」吗？`)
  if (!ok) return
  deleteCustomCase(caseId.value)
  await caseStore.loadCases(true)
  await router.push('/opportunities')
}

function onCaseCommand(command: string): void {
  if (command === 'edit') openEditCase()
  if (command === 'delete') void deleteCase()
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div class="head-top">
        <div>
          <div class="title-line">
            <h1 class="page-title">{{ summary?.displayName ?? caseId }}</h1>
            <span class="chip">{{ caseId }}</span>
            <span v-if="summary?.demoMeta" class="tag-demo">演示名称</span>
            <span v-if="summary?.isCustom" class="tag-demo">自定义</span>
            <span v-if="!savedCase" class="tag-demo">Mock 分析</span>
          </div>
          <p class="page-subtitle">
            客户：{{ summary?.customer ?? '—' }} · {{ summary?.firstDate }} →
            {{ summary?.lastDate }} · {{ summary?.seqCount ?? 0 }} 条轨迹 · 当前阶段
            <StageBadge :stage="currentStage" />
          </p>
        </div>
        <div class="head-actions">
          <el-button
            v-if="isSavedCase(caseId) || canSubmitDemoVisit(caseId)"
            type="primary"
            @click="router.push(`/opportunities/${caseId}/visits/new`)"
          >
            新增拜访
          </el-button>
          <el-button
            v-if="summary?.isCustom && !savedCase"
            type="primary"
            plain
            @click="router.push(`/opportunities/${caseId}/visits`)"
          >
            拜访管理
          </el-button>
          <el-dropdown v-if="summary?.isCustom && !savedCase" @command="onCaseCommand">
            <el-button>
              更多
              <el-icon><ArrowDown /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="edit">编辑商机</el-dropdown-item>
                <el-dropdown-item command="delete" divided>删除商机</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <el-button v-if="!savedCase" :icon="Download" @click="exportOpen = true">导出</el-button>
          <el-button
            v-if="!savedCase"
            :icon="Refresh"
            :loading="analysisStore.status === 'loading'"
            @click="rerun"
          >
            重新分析
          </el-button>
        </div>
      </div>

      <StageStepper :current="currentStage" />

      <SeqCutoffControl
        :model-value="caseStore.selectedSeq"
        :min="caseStore.minSeq"
        :max="caseStore.maxSeq"
        :date="caseStore.selectedFeature?.date"
        :stage="caseStore.selectedFeature?.stage_after"
        :after-visit="caseStore.selectedAfterVisit"
        @update:model-value="onSeqChange"
      />

      <div
        v-if="topRisk"
        class="blocking-banner"
        :class="topRisk.entry.level"
        role="button"
        tabindex="0"
        @click="openRisk(topRisk.key)"
        @keydown.enter="openRisk(topRisk.key)"
      >
        <div class="banner-icon">
          <el-icon><Warning /></el-icon>
        </div>
        <div class="banner-body">
          <div class="banner-title">
            当前关键阻碍：{{ RISK_LABELS[topRisk.key] }}
            <RiskStatusTag :status="topRisk.entry.status" />
            <RiskLevelTag :level="topRisk.entry.level" />
            <span class="level-hint">参考</span>
          </div>
          <div class="banner-desc">{{ topRisk.entry.claim }}</div>
        </div>
        <div class="banner-meta">证据 {{ topRisk.entry.evidence.length }} 条 →</div>
      </div>
      <div v-else-if="snapshot" class="blocking-banner calm">
        <div class="banner-icon">
          <el-icon><Warning /></el-icon>
        </div>
        <div class="banner-body">
          <div class="banner-title">
            {{ uncertainCount > 0 ? `当前有 ${uncertainCount} 类信息待确认` : '当前无明显风险' }}
          </div>
          <div class="banner-desc">
            {{
              uncertainCount > 0
                ? '资料不足的类别显示为待确认，不能当作无风险。'
                : '仍建议在后续沟通中持续确认预算与决策链。'
            }}
          </div>
        </div>
      </div>
    </div>

    <div class="detail-layout">
      <aside class="detail-side">
        <div class="side-card">
          <h3 class="side-title">商机摘要</h3>
          <div class="side-row">
            <span>商机</span><b>{{ summary?.displayName ?? caseId }}</b>
          </div>
          <div class="side-row">
            <span>案例 ID</span><b>{{ caseId }}</b>
          </div>
          <div class="side-row">
            <span>客户</span><b>{{ summary?.customer ?? '—' }}</b>
          </div>
          <div class="side-row">
            <span>轨迹</span><b>{{ summary?.seqCount ?? 0 }} 条</b>
          </div>
          <div class="side-row">
            <span>当前阶段</span><b>{{ currentStage }}</b>
          </div>
          <div class="side-row">
            <span>截至</span><b>第 {{ caseStore.selectedSeq }} 条记录</b>
          </div>
          <div class="side-row">
            <span>拜访</span
            ><b>{{
              caseStore.selectedAfterVisit ? `第 ${caseStore.selectedAfterVisit} 次` : '—'
            }}</b>
          </div>
          <div class="side-row">
            <span>日期</span><b>{{ caseStore.selectedFeature?.date ?? '—' }}</b>
          </div>
        </div>

        <nav v-if="savedCase" class="sub-nav saved-trail" aria-label="拜访轨迹">
          <button
            v-for="visit in caseStore.features"
            :key="visit.seq"
            type="button"
            class="sub-nav-item"
            :class="{ active: visit.seq === caseStore.selectedSeq }"
            :aria-current="visit.seq === caseStore.selectedSeq ? 'step' : undefined"
            @click="onSeqChange(visit.seq)"
          >
            <span>第 {{ visit.seq }} 次 · {{ visit.date }}</span>
          </button>
        </nav>
        <nav class="sub-nav" aria-label="商机详情导航">
          <button
            v-for="item in navItems"
            :key="item.path"
            class="sub-nav-item"
            :class="{ active: isNavActive(item.path) }"
            type="button"
            @click="navTo(item.path)"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.label }}</span>
          </button>
        </nav>

        <div v-if="!savedCase" class="side-card meta-card">
          <div class="side-row">
            <span>分析引擎</span><b>{{ analysisStore.bundle?.meta.modelName ?? '—' }}</b>
          </div>
          <div class="side-row">
            <span>模型配置</span
            ><b>{{ modelStore.activeProvider.name }} · {{ modelStore.active.model }}</b>
          </div>
          <div class="side-row">
            <span>Prompt</span><b>{{ analysisStore.bundle?.meta.promptVersion ?? '—' }}</b>
          </div>
          <div class="side-row">
            <span>快照</span><b>{{ analysisStore.bundle?.risks.length ?? 0 }} 条</b>
          </div>
          <div v-if="!modelStore.configured" class="side-row">
            <span>模型状态</span>
            <RouterLink class="model-link" to="/settings/models">未配置，去设置 →</RouterLink>
          </div>
        </div>
      </aside>

      <section class="detail-main">
        <div v-if="caseStore.error" class="section-card">
          <div class="empty-box">
            <strong>案例加载失败</strong>
            <span>{{ caseStore.error }}</span>
            <div style="margin-top: 12px">
              <el-button type="primary" @click="loadCase(caseId)">重试</el-button>
            </div>
          </div>
        </div>

        <div
          v-else-if="
            caseStore.loading ||
            analysisStore.status === 'loading' ||
            analysisStore.status === 'idle'
          "
          class="section-card"
        >
          <div class="skeleton-title"></div>
          <div class="skeleton-line"></div>
          <div class="skeleton-line short"></div>
          <div class="skeleton-line"></div>
          <p class="muted small">
            {{ savedCase ? '正在读取已保存的拜访和分析…' : '正在加载案例并生成风险快照…' }}
          </p>
        </div>

        <div v-else-if="analysisStore.status === 'error'" class="section-card">
          <div class="empty-box">
            <strong>分析失败</strong>
            <span>{{ analysisStore.error }}</span>
            <div style="margin-top: 12px">
              <el-button type="primary" @click="rerun">重试</el-button>
            </div>
          </div>
        </div>

        <SavedAnalysis
          v-else-if="savedCase && !snapshot && caseStore.selectedSeq > 0"
          :case-id="caseId"
          :seq="caseStore.selectedSeq"
          :retry-pending="isSavedCase(caseId)"
          @resolved="rerun"
        />
        <RouterView v-else />
      </section>
    </div>

    <ExportDialog v-model="exportOpen" />

    <el-dialog v-model="editOpen" title="编辑商机" width="480px">
      <el-form label-width="80px">
        <el-form-item label="商机名称">
          <el-input v-model="editName" placeholder="商机名称" />
        </el-form-item>
        <el-form-item label="客户">
          <el-input v-model="editCustomer" placeholder="客户名称" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editOpen = false">取消</el-button>
        <el-button type="primary" @click="saveEditCase">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.saved-trail {
  max-height: 230px;
  overflow-y: auto;
}

.head-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 10px;
}

.title-line {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.head-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

.page-header :deep(.stepper) {
  margin: 10px 0 14px;
}

.blocking-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
  padding: 12px 14px;
  border: 1px solid #f6c9cd;
  border-radius: 10px;
  background: #fdf3f4;
  cursor: pointer;
  transition: box-shadow 0.15s ease;
}

.blocking-banner:hover {
  box-shadow: 0 4px 14px rgba(180, 35, 42, 0.12);
}

.blocking-banner.calm {
  border-color: var(--border);
  background: #f8f9fd;
  cursor: default;
}

.banner-icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: 50%;
  color: #b4232a;
  background: #fbe1e3;
}

.blocking-banner.calm .banner-icon {
  color: var(--text-secondary);
  background: #eceff6;
}

.banner-body {
  min-width: 0;
  flex: 1;
}

.banner-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 650;
  flex-wrap: wrap;
}

.level-hint {
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 500;
}

.banner-desc {
  margin-top: 2px;
  color: var(--text-secondary);
  font-size: 12px;
}

.banner-meta {
  color: var(--text-secondary);
  font-size: 12px;
  white-space: nowrap;
}

.meta-card {
  font-size: 12px;
}

.model-link {
  color: var(--brand-deep);
  font-weight: 600;
}

.skeleton-title,
.skeleton-line {
  height: 14px;
  margin-bottom: 12px;
  border-radius: 6px;
  background: linear-gradient(90deg, #f1f3f9, #fafbff, #f1f3f9);
  background-size: 200% 100%;
  animation: shimmer 1.2s infinite;
}

.skeleton-title {
  width: 40%;
  height: 20px;
}

.skeleton-line {
  width: 100%;
}

.skeleton-line.short {
  width: 60%;
}

@keyframes shimmer {
  from {
    background-position: 200% 0;
  }
  to {
    background-position: -200% 0;
  }
}

@media (max-width: 900px) {
  .head-top {
    flex-direction: column;
  }

  .head-actions {
    width: 100%;
  }
}
</style>
