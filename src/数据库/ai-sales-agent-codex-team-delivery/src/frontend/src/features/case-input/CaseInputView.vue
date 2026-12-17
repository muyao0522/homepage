<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Plus, Upload } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import { saveCustomCase } from '@/mocks/customCases'
import { featureRecordSchema } from '@/api/schemas'
import { createSavedOpportunity, savedCasesEnabled } from '@/api/savedVisits'
import { downloadText } from '@/utils/export'
import { STAGES, type ChangeValue, type FeatureRecord, type StageName } from '@/types/domain'

interface ChangeDraft {
  field: string
  label: string
  old: string
  new: string
  evidence: string
}

const router = useRouter()
const caseStore = useCaseStore()

const today = new Date().toISOString().slice(0, 10)
const casePrefix = savedCasesEnabled ? 'custom_db_' : 'custom_'
const form = reactive({
  caseId: `${casePrefix}${Date.now()}`,
  displayName: '',
  customer: '',
  date: today,
  stageBefore: '需求确认' as StageName,
  stageAfter: '需求确认' as StageName,
})

const changes = ref<ChangeDraft[]>([{ field: '', label: '', old: '', new: '', evidence: '' }])
const facts = ref<{ text: string }[]>([{ text: '' }])
const errors = ref<string[]>([])
const fileInput = ref<HTMLInputElement | null>(null)
const uploading = ref(false)
const saving = ref(false)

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

function normalizeCaseId(raw: string): string {
  const clean = raw.trim().replace(/[^\w-]/g, '_')
  if (!clean) return ''
  if (savedCasesEnabled) {
    return clean.startsWith(casePrefix) ? clean : `${casePrefix}${clean.replace(/^custom_/, '')}`
  }
  return clean.startsWith('custom_') ? clean : `custom_${clean}`
}

function buildFeature(): FeatureRecord {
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
  return {
    case_id: normalizeCaseId(form.caseId),
    seq: 1,
    after_visit: 1,
    date: form.date,
    stage_before: form.stageBefore,
    stage_after: form.stageAfter,
    stage_changed: stageChanged.value,
    changes: validChanges,
    new_facts: validFacts,
    cadence: {
      days_since_last_change: 0,
      days_since_first: 0,
      changes_count: validChanges.length,
    },
  }
}

function validate(): FeatureRecord | null {
  errors.value = []
  if (!form.displayName.trim()) errors.value.push('请填写商机名称')
  if (!form.date) errors.value.push('请选择拜访日期')
  const feature = buildFeature()
  if (!feature.case_id) errors.value.push('案例 ID 不能为空')
  if (!feature.changes.length) errors.value.push('至少填写一条拜访变更')
  const withEvidence = feature.changes.filter((item) => item.evidence)
  if (savedCasesEnabled && withEvidence.length !== feature.changes.length) {
    errors.value.push('每条变更都需要填写证据原文')
  } else if (feature.changes.length && !withEvidence.length) {
    errors.value.push('至少一条变更需要填写证据原文，否则无法做证据追溯')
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
  if (saving.value) return
  const feature = validate()
  if (!feature) return
  if (feature.case_id === 'case_01' || /^case_\d+$/.test(feature.case_id)) {
    errors.value.push('案例 ID 不能与官方案例冲突，请使用 custom_ 前缀')
    return
  }
  saving.value = true
  try {
    if (savedCasesEnabled) {
      await createSavedOpportunity(form.displayName.trim(), form.customer.trim(), feature)
      await caseStore.loadCases(true)
      await router.push(`/opportunities/${feature.case_id}/risks?at=1`)
      return
    }
    saveCustomCase({
      caseId: feature.case_id,
      displayName: form.displayName.trim(),
      customer: form.customer.trim() || undefined,
      features: [feature],
      createdAt: new Date().toISOString(),
    })
    await caseStore.loadCases(true)
    await router.push(`/opportunities/${feature.case_id}/risks?at=1`)
  } catch (err) {
    errors.value.push(err instanceof Error ? err.message : '保存失败，请重试')
  } finally {
    saving.value = false
  }
}

function reset(): void {
  form.caseId = `${casePrefix}${Date.now()}`
  form.displayName = ''
  form.customer = ''
  form.date = today
  form.stageBefore = '需求确认'
  form.stageAfter = '需求确认'
  changes.value = [{ field: '', label: '', old: '', new: '', evidence: '' }]
  facts.value = [{ text: '' }]
  errors.value = []
}

function pickFile(): void {
  fileInput.value?.click()
}

async function onFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  uploading.value = true
  errors.value = []
  try {
    const raw = await file.text()
    const records = parseFeatures(raw)
    const caseIds = new Set(records.map((item) => item.case_id))
    if (caseIds.size !== 1) throw new Error('一次只能上传同一个 case_id 的轨迹')
    const caseId = records[0]!.case_id
    if (!caseId.startsWith('custom_')) {
      throw new Error('上传文件中的 case_id 必须以 custom_ 开头，避免覆盖官方案例')
    }
    const seqs = new Set<number>()
    for (const record of records) {
      if (seqs.has(record.seq)) throw new Error(`seq ${record.seq} 重复`)
      seqs.add(record.seq)
    }
    const sorted = [...records].sort((a, b) => a.seq - b.seq)
    const displayName =
      form.displayName.trim() || file.name.replace(/\.(json|jsonl)$/i, '') || caseId
    saveCustomCase({
      caseId,
      displayName,
      customer: form.customer.trim() || undefined,
      features: sorted,
      createdAt: new Date().toISOString(),
    })
    await caseStore.loadCases(true)
    await router.push(`/opportunities/${caseId}/risks?at=${sorted[sorted.length - 1]!.seq}`)
  } catch (err) {
    errors.value.push(err instanceof Error ? err.message : '文件解析失败')
  } finally {
    uploading.value = false
    input.value = ''
  }
}

function parseFeatures(raw: string): FeatureRecord[] {
  const text = raw.trim()
  if (!text) throw new Error('文件为空')
  let values: unknown[]
  try {
    const parsed = JSON.parse(text) as unknown
    if (Array.isArray(parsed)) {
      values = parsed
    } else if (parsed && typeof parsed === 'object') {
      const obj = parsed as Record<string, unknown>
      values = Array.isArray(obj.features) ? obj.features : [parsed]
    } else {
      throw new Error('JSON 顶层必须是对象或数组')
    }
  } catch {
    values = text
      .split(/\r?\n/)
      .filter((line) => line.trim())
      .map((line, index) => {
        try {
          return JSON.parse(line) as unknown
        } catch {
          throw new Error(`第 ${index + 1} 行不是合法 JSON`)
        }
      })
  }
  return values.map((value, index) => {
    const parsed = featureRecordSchema.safeParse(value)
    if (!parsed.success) {
      throw new Error(
        `第 ${index + 1} 条记录校验失败：${parsed.error.issues[0]?.message ?? '字段不完整'}`,
      )
    }
    return parsed.data as FeatureRecord
  })
}

function downloadSample(): void {
  const sample: FeatureRecord = {
    case_id: 'custom_demo',
    seq: 1,
    after_visit: 1,
    date: today,
    stage_before: '需求确认',
    stage_after: '方案探讨',
    stage_changed: true,
    changes: [
      {
        field: 'budget.status',
        label: '预算状态',
        old: null,
        new: '预算仍在审批中，预计下月上报',
        evidence: '客户说预算还在走流程，预计下个月才能上会。',
      },
    ],
    new_facts: ['预算审批尚未完成'],
    cadence: { days_since_last_change: 0, days_since_first: 0, changes_count: 1 },
  }
  downloadText(
    'feature_sample.json',
    JSON.stringify(sample, null, 2),
    'application/json;charset=utf-8',
  )
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h1 class="page-title">新建商机</h1>
      <p class="page-subtitle">
        {{
          savedCasesEnabled
            ? '填写商机信息和首条拜访记录，保存后系统会进行风险、结局和策略分析。'
            : '手动录入首条拜访记录，或上传 FeatureRecord JSON/JSONL。'
        }}
      </p>
    </div>

    <div class="input-layout">
      <div class="section-card">
        <h2 class="card-title">基本信息</h2>
        <div class="form-grid">
          <div class="field">
            <label class="field-label">商机名称 *</label>
            <el-input v-model="form.displayName" placeholder="例如 研发数据 MCP 平台" />
          </div>
          <div class="field">
            <label class="field-label">客户名称</label>
            <el-input v-model="form.customer" placeholder="例如 华东智造集团" />
          </div>
          <div class="field">
            <label class="field-label">案例 ID</label>
            <el-input v-model="form.caseId" placeholder="custom_xxx">
              <template #prefix><span class="muted small">ID</span></template>
            </el-input>
            <div class="field-hint">必须以 custom_ 开头，避免覆盖官方案例。</div>
          </div>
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
            <div class="field-hint">
              {{ stageChanged ? '阶段发生变化，将写入 stage_changed=true' : '阶段未变化' }}
            </div>
          </div>
        </div>

        <div class="section-head">
          <h2 class="card-title">拜访变更</h2>
          <el-button size="small" :icon="Plus" @click="addChange">添加变更</el-button>
        </div>
        <p class="muted small section-tip">
          每条变更包含 field、label、old、new、evidence；证据原文必须能在拜访记录中查到。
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
              placeholder="证据原文，例如：客户说预算还在走流程，预计下个月才能上会。"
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
          <el-button type="primary" :loading="saving" @click="save">
            {{ savedCasesEnabled ? '保存商机' : '保存并分析' }}
          </el-button>
          <el-button @click="reset">重置</el-button>
        </div>

        <div v-if="errors.length" class="error-box">
          <div class="error-title">请先修正以下问题：</div>
          <ul>
            <li v-for="item in errors" :key="item">{{ item }}</li>
          </ul>
        </div>
      </div>

      <aside class="side-stack">
        <div v-if="!savedCasesEnabled" class="section-card">
          <h3 class="panel-title">上传 JSON / JSONL</h3>
          <p class="muted small">
            适合已经有多条拜访轨迹的情况。文件中的 case_id 必须以 custom_ 开头。
          </p>
          <el-button :icon="Upload" :loading="uploading" @click="pickFile">选择文件</el-button>
          <el-button link @click="downloadSample">下载示例</el-button>
          <input
            ref="fileInput"
            type="file"
            accept=".json,.jsonl,application/json"
            hidden
            @change="onFile"
          />
        </div>

        <div class="section-card">
          <h3 class="panel-title">字段说明</h3>
          <ul class="field-list">
            <li><b>field</b>：字段路径，例如 `budget.status`</li>
            <li><b>label</b>：中文标签，例如“预算状态”</li>
            <li><b>old / new</b>：变化前后值，支持字符串、数组、对象</li>
            <li><b>evidence</b>：原文证据，风险判断必须能追溯到它</li>
            <li><b>new_facts</b>：本次新增的事实</li>
            <li><b>cadence</b>：距上次变化、距首次、变化数量</li>
          </ul>
          <p class="muted small">
            这是第一个
            Agent（风险诊断）的输入。前端只负责录入和校验，不负责把自由文本猜成结构化字段。
          </p>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.input-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 16px;
  align-items: start;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 16px;
}

.field {
  min-width: 0;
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
  line-height: 1.5;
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

.side-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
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
  .input-layout,
  .form-grid,
  .change-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
