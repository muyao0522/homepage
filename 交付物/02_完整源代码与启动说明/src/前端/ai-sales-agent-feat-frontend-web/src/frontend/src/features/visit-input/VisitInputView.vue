<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import dayjs from 'dayjs'
import { Plus } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import {
  deleteCustomVisit,
  getCustomCase,
  saveCustomCase,
  updateCustomVisit,
} from '@/mocks/customCases'
import { isDbCase, opportunityApi } from '@/api/opportunities'
import { featureRecordSchema } from '@/api/schemas'
import { STAGES, type ChangeValue, type FeatureRecord, type StageName } from '@/types/domain'

interface ChangeDraft {
  field: string
  label: string
  old: string
  new: string
  evidence: string
}

const route = useRoute()
const router = useRouter()
const caseStore = useCaseStore()

const caseId = computed(() => String(route.params.caseId ?? ''))
const editSeq = computed(() => Number(route.params.seq) || 0)
// 数据库商机写 PostgreSQL；本地自定义商机写 localStorage；演示/官方案例只读。
const mode = ref<'db' | 'local' | 'readonly'>('readonly')
const displayName = ref('')
const features = ref<FeatureRecord[]>([])
const loading = ref(false)
const loadError = ref('')

async function load(): Promise<void> {
  const id = caseId.value
  loading.value = true
  loadError.value = ''
  try {
    if (isDbCase(id)) {
      await caseStore.loadCases()
      mode.value = 'db'
      displayName.value = caseStore.cases.find((item) => item.caseId === id)?.displayName ?? id
      features.value = (await opportunityApi.visits(id)).sort((a, b) => a.seq - b.seq)
    } else {
      const found = getCustomCase(id)
      if (found) {
        mode.value = 'local'
        displayName.value = found.displayName
        features.value = [...found.features].sort((a, b) => a.seq - b.seq)
      } else {
        mode.value = 'readonly'
        displayName.value = id
        features.value = []
      }
    }
  } catch (err) {
    loadError.value = err instanceof Error ? err.message : '拜访数据加载失败'
    features.value = []
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(caseId, () => {
  void load()
})

const existing = computed(() =>
  editSeq.value ? features.value.find((item) => item.seq === editSeq.value) : undefined,
)
const isEdit = computed(() => Boolean(existing.value))
const last = computed(() => features.value[features.value.length - 1])
const previous = computed(() =>
  isEdit.value
    ? features.value.find((item) => item.seq === editSeq.value - 1)
    : features.value[features.value.length - 1],
)
const first = computed(() => features.value[0])

const today = new Date().toISOString().slice(0, 10)
const form = reactive({
  date: today,
  stageBefore: '需求确认' as StageName,
  stageAfter: '需求确认' as StageName,
})
const changes = ref<ChangeDraft[]>([{ field: '', label: '', old: '', new: '', evidence: '' }])
const facts = ref<{ text: string }[]>([{ text: '' }])
const errors = ref<string[]>([])

watch(
  () => last.value,
  (value) => {
    if (!value || isEdit.value) return
    form.stageBefore = value.stage_after
    form.stageAfter = value.stage_after
  },
  { immediate: true },
)

watch(
  () => existing.value,
  (value) => {
    if (!value) return
    form.date = value.date
    form.stageBefore = value.stage_before
    form.stageAfter = value.stage_after
    changes.value = value.changes.length
      ? value.changes.map((change) => ({
          field: change.field,
          label: change.label,
          old: valueToString(change.old),
          new: valueToString(change.new),
          evidence: change.evidence,
        }))
      : [{ field: '', label: '', old: '', new: '', evidence: '' }]
    facts.value = value.new_facts.length
      ? value.new_facts.map((text) => ({ text }))
      : [{ text: '' }]
  },
  { immediate: true },
)

function valueToString(value: ChangeValue): string {
  if (value === null) return ''
  if (typeof value === 'string') return value
  return JSON.stringify(value)
}

const stageChanged = computed(() => form.stageBefore !== form.stageAfter)

function addChange(): void {
  changes.value.push({ field: '', label: '', old: '', new: '', evidence: '' })
}

function removeChange(index: number): void {
  changes.value.splice(index, 1)
  if (!changes.value.length) addChange()
}

function addFact(): void {
  facts.value.push({ text: '' })
}

function removeFact(index: number): void {
  facts.value.splice(index, 1)
  if (!facts.value.length) facts.value.push({ text: '' })
}

function parseValue(raw: string): ChangeValue {
  const text = raw.trim()
  if (!text) return null
  if (text.startsWith('[') || text.startsWith('{')) {
    try {
      const parsed = JSON.parse(text) as unknown
      if (Array.isArray(parsed)) return parsed.map((item) => String(item))
      if (parsed && typeof parsed === 'object') {
        return Object.fromEntries(
          Object.entries(parsed as Record<string, unknown>).map(([key, value]) => [
            key,
            String(value),
          ]),
        )
      }
    } catch {
      return text
    }
  }
  return text
}

function daysBetween(from: string, to: string): number {
  const diff = dayjs(to).diff(dayjs(from), 'day')
  return Number.isFinite(diff) ? Math.max(0, diff) : 0
}

function buildFeature(): FeatureRecord {
  const seq = isEdit.value ? editSeq.value : (last.value?.seq ?? 0) + 1
  const validChanges = changes.value
    .filter((item) => item.field.trim() || item.new.trim() || item.evidence.trim())
    .map((item) => ({
      field: item.field.trim() || 'custom.field',
      label: item.label.trim() || '自定义变更',
      old: parseValue(item.old),
      new: parseValue(item.new),
      evidence: item.evidence.trim(),
    }))
  const validFacts = facts.value.map((item) => item.text.trim()).filter(Boolean)
  const lastDate = previous.value?.date ?? form.date
  const firstDate = first.value?.date ?? form.date

  return {
    case_id: caseId.value,
    seq,
    after_visit: seq,
    date: form.date,
    stage_before: form.stageBefore,
    stage_after: form.stageAfter,
    stage_changed: stageChanged.value,
    changes: validChanges,
    new_facts: validFacts,
    cadence: {
      days_since_last_change: validChanges.length
        ? 0
        : (previous.value?.cadence.days_since_last_change ?? 0) + daysBetween(lastDate, form.date),
      days_since_first: daysBetween(firstDate, form.date),
      changes_count: validChanges.length,
    },
  }
}

function validate(): FeatureRecord | null {
  errors.value = []
  if (mode.value === 'readonly') {
    errors.value.push('演示/官方案例只读，不能编辑拜访')
    return null
  }
  if (editSeq.value && !existing.value) {
    errors.value.push(`第 ${editSeq.value} 次拜访不存在`)
    return null
  }
  if (!form.date) errors.value.push('请选择拜访日期')
  const feature = buildFeature()
  if (!feature.changes.length && !feature.new_facts.length) {
    errors.value.push('本次拜访至少填写一条变更或一条新事实')
  }
  if (feature.changes.length && !feature.changes.some((item) => item.evidence)) {
    errors.value.push('至少一条变更需要填写证据原文')
  }
  const parsed = featureRecordSchema.safeParse(feature)
  if (!parsed.success) {
    errors.value.push(
      ...parsed.error.issues.map((issue) => `${issue.path.join('.')}：${issue.message}`),
    )
  }
  return errors.value.length ? null : feature
}

async function save(): Promise<void> {
  if (mode.value === 'readonly') return
  const feature = validate()
  if (!feature) return
  try {
    if (mode.value === 'db') {
      if (isEdit.value) {
        await opportunityApi.updateVisit(caseId.value, feature)
        await opportunityApi.waitForReanalysis(caseId.value)
      } else {
        await opportunityApi.appendVisit(caseId.value, feature)
      }
    } else if (isEdit.value) {
      updateCustomVisit(caseId.value, editSeq.value, feature)
    } else {
      const record = getCustomCase(caseId.value)
      if (!record) throw new Error('自定义商机不存在')
      saveCustomCase({
        ...record,
        features: [...record.features, feature].sort((a, b) => a.seq - b.seq),
      })
    }
    await caseStore.loadCases(true)
    await router.push(`/opportunities/${caseId.value}/risks?at=${feature.seq}`)
  } catch (err) {
    errors.value.push(err instanceof Error ? err.message : '保存失败')
  }
}

async function remove(): Promise<void> {
  if (!isEdit.value) return
  const ok = window.confirm(`确定删除第 ${editSeq.value} 次拜访吗？删除后 seq 会重新编号。`)
  if (!ok) return
  try {
    if (mode.value === 'db') {
      await opportunityApi.deleteVisit(caseId.value, editSeq.value)
      await opportunityApi.waitForReanalysis(caseId.value)
      await caseStore.loadCases(true)
      const remaining = await opportunityApi.visits(caseId.value)
      if (!remaining.length) {
        await router.push('/opportunities')
        return
      }
      await router.push(`/opportunities/${caseId.value}/visits`)
      return
    }
    deleteCustomVisit(caseId.value, editSeq.value)
    await caseStore.loadCases(true)
    if (!getCustomCase(caseId.value)) {
      await router.push('/opportunities')
      return
    }
    await router.push(`/opportunities/${caseId.value}/visits`)
  } catch (err) {
    errors.value.push(err instanceof Error ? err.message : '删除失败')
  }
}

function cancel(): void {
  void router.push(`/opportunities/${caseId.value}/risks?at=${last.value?.seq ?? 1}`)
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div class="head-row">
        <div>
          <h1 class="page-title">{{ isEdit ? '编辑拜访' : '新增拜访' }}</h1>
          <p class="page-subtitle">
            {{
              isEdit
                ? `修改「${displayName || caseId}」第 ${editSeq} 次拜访`
                : `追加到「${displayName || caseId}」的轨迹末尾；保存后自动生成新的分析快照。`
            }}
          </p>
        </div>
        <el-button @click="cancel">返回详情</el-button>
      </div>
    </div>

    <div v-if="loading" class="section-card">
      <div class="empty-box">
        <strong>正在加载拜访数据…</strong>
      </div>
    </div>

    <div v-else-if="loadError" class="section-card">
      <div class="empty-box">
        <strong>加载失败</strong>
        <span>{{ loadError }}</span>
        <div style="margin-top: 12px">
          <el-button type="primary" @click="load">重试</el-button>
        </div>
      </div>
    </div>

    <div v-else-if="mode === 'readonly'" class="section-card">
      <div class="empty-box">
        <strong>该案例不可追加拜访</strong>
        <span>演示/官方案例是只读数据；数据库商机和本地自定义商机支持编辑拜访。</span>
        <div style="margin-top: 12px">
          <el-button type="primary" @click="router.push('/cases/new')">新建商机</el-button>
        </div>
      </div>
    </div>

    <div v-else class="visit-layout">
      <div class="section-card">
        <div class="previous">
          <span class="muted small">{{ isEdit ? '正在编辑' : '上一次拜访' }}</span>
          <b v-if="isEdit">第 {{ editSeq }} 次 · {{ existing?.date ?? '—' }}</b>
          <b v-else>第 {{ last?.seq ?? 0 }} 次 · {{ last?.date ?? '—' }}</b>
          <span v-if="!isEdit" class="chip">{{ last?.stage_after ?? '—' }}</span>
          <span class="muted small">
            {{ isEdit ? '保存后覆盖当前记录' : `本次将写入第 ${(last?.seq ?? 0) + 1} 次` }}
          </span>
        </div>

        <div class="form-grid">
          <div class="field">
            <label class="field-label">拜访日期 *</label>
            <el-date-picker
              v-model="form.date"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择日期"
              style="width: 100%"
            />
          </div>
          <div class="field">
            <label class="field-label">拜访前阶段</label>
            <el-select v-model="form.stageBefore" style="width: 100%">
              <el-option v-for="item in STAGES" :key="item" :label="item" :value="item" />
            </el-select>
          </div>
          <div class="field">
            <label class="field-label">拜访后阶段</label>
            <el-select v-model="form.stageAfter" style="width: 100%">
              <el-option v-for="item in STAGES" :key="item" :label="item" :value="item" />
            </el-select>
            <div class="field-hint">{{ stageChanged ? '阶段发生变化' : '阶段未变化' }}</div>
          </div>
        </div>

        <div class="section-head">
          <h2 class="card-title">拜访变更</h2>
          <el-button size="small" :icon="Plus" @click="addChange">添加变更</el-button>
        </div>
        <p class="muted small section-tip">
          没有变更可以只填“新事实”；有变更时至少一条需要填写证据原文。
        </p>

        <div v-for="(change, index) in changes" :key="index" class="change-card">
          <div class="change-head">
            <span>变更 {{ index + 1 }}</span>
            <el-button link type="danger" @click="removeChange(index)">删除</el-button>
          </div>
          <div class="change-grid">
            <el-input v-model="change.field" placeholder="field，例如 budget.status" />
            <el-input v-model="change.label" placeholder="label，例如 预算状态" />
            <el-input v-model="change.old" placeholder="old（可选，支持 JSON 数组/对象）" />
            <el-input v-model="change.new" placeholder="new（必填）" />
            <el-input
              v-model="change.evidence"
              class="full"
              type="textarea"
              :rows="2"
              placeholder="证据原文，例如：客户说预算还在走流程。"
            />
          </div>
        </div>

        <div class="section-head">
          <h2 class="card-title">新事实</h2>
          <el-button size="small" :icon="Plus" @click="addFact">添加事实</el-button>
        </div>
        <div v-for="(fact, index) in facts" :key="index" class="fact-row">
          <el-input v-model="fact.text" :placeholder="`新事实 ${index + 1}`" />
          <el-button link type="danger" @click="removeFact(index)">删除</el-button>
        </div>

        <div class="actions">
          <el-button type="primary" @click="save">{{ isEdit ? '保存修改' : '保存拜访' }}</el-button>
          <el-button @click="cancel">取消</el-button>
          <el-button v-if="isEdit" type="danger" plain @click="remove">删除本次拜访</el-button>
        </div>

        <div v-if="errors.length" class="error-box">
          <div class="error-title">请先修正以下问题：</div>
          <ul>
            <li v-for="item in errors" :key="item">{{ item }}</li>
          </ul>
        </div>
      </div>

      <aside class="section-card">
        <h3 class="panel-title">轨迹规则</h3>
        <ul class="field-list">
          <li>每次拜访生成一个新的 <b>seq</b>，从 1 递增。</li>
          <li><b>stage_before</b> 默认取上一次的 stage_after。</li>
          <li><b>cadence</b> 自动计算距上次变化、距首次和变化数量。</li>
          <li>分析只使用当前 seq 及之前的记录，不能读取未来。</li>
          <li>没有变更的拜访可作为“无变化记录”保留。</li>
        </ul>
        <p class="muted small">保存后会自动进入新快照；可以在详情页用“截至”滑块回看历史。</p>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.head-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.visit-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
  align-items: start;
}

.previous {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 16px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8f9fd;
  font-size: 12px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px 16px;
}

.field-label {
  display: block;
  margin-bottom: 5px;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.field-hint {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 11px;
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 22px;
}

.section-head .card-title {
  margin-bottom: 0;
}

.section-tip {
  margin: 6px 0 12px;
}

.change-card {
  margin-bottom: 12px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fbfcff;
}

.change-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.change-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.change-grid .full {
  grid-column: 1 / -1;
}

.fact-row {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}

.actions {
  display: flex;
  gap: 8px;
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
}

.error-box {
  margin-top: 14px;
  padding: 10px 12px;
  border: 1px solid #f6c9cd;
  border-radius: 8px;
  background: #fdf2f3;
  color: #8f1d24;
  font-size: 12px;
}

.error-title {
  margin-bottom: 4px;
  font-weight: 600;
}

.error-box ul {
  margin: 0;
  padding-left: 18px;
}

.panel-title {
  margin: 0 0 8px;
  font-size: 15px;
  font-weight: 650;
}

.field-list {
  margin: 0;
  padding-left: 18px;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.9;
}

.field-list b {
  color: var(--text-primary);
}

@media (max-width: 900px) {
  .visit-layout,
  .form-grid,
  .change-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .head-row {
    flex-direction: column;
  }
}
</style>
