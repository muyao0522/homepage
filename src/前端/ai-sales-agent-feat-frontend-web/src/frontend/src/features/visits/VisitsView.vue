<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import { USE_MOCK } from '@/api/client'
import { isDbCase, planApi } from '@/api/opportunities'
import type { PlanRecord, PlanStatus } from '@/types/chat'

const STATUS_LABELS: Record<PlanStatus, string> = {
  planned: '计划中',
  done: '已完成',
  cancelled: '已取消',
}

const STATUS_TYPES: Record<PlanStatus, 'warning' | 'success' | 'info'> = {
  planned: 'warning',
  done: 'success',
  cancelled: 'info',
}

const router = useRouter()
const caseStore = useCaseStore()

const plans = ref<PlanRecord[]>([])
const loading = ref(false)
const error = ref('')
const filter = ref<'all' | PlanStatus>('all')
const dialogOpen = ref(false)
const saving = ref(false)
const editingId = ref('')
const form = reactive({
  caseId: '',
  planDate: '',
  purpose: '',
  status: 'planned' as PlanStatus,
})

const enabled = !USE_MOCK
const selectableCases = computed(() => caseStore.cases.filter((item) => isDbCase(item.caseId)))
const filtered = computed(() =>
  filter.value === 'all' ? plans.value : plans.value.filter((item) => item.status === filter.value),
)
const plannedCount = computed(() => plans.value.filter((item) => item.status === 'planned').length)
const doneCount = computed(() => plans.value.filter((item) => item.status === 'done').length)

onMounted(async () => {
  if (!caseStore.cases.length) await caseStore.loadCases()
  await loadPlans()
})

async function loadPlans(): Promise<void> {
  if (!enabled) {
    error.value = '当前为演示模式，拜访计划需要数据服务 8790。'
    return
  }
  loading.value = true
  error.value = ''
  try {
    plans.value = await planApi.list()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '拜访计划加载失败'
  } finally {
    loading.value = false
  }
}

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

function openCreate(): void {
  if (!selectableCases.value.length) {
    ElMessage.warning('还没有数据库商机，请先在对话或“新建商机”里创建')
    return
  }
  editingId.value = ''
  form.caseId = selectableCases.value[0]?.caseId ?? ''
  form.planDate = today()
  form.purpose = ''
  form.status = 'planned'
  dialogOpen.value = true
}

function openEdit(row: Record<string, unknown>): void {
  const plan = row as unknown as PlanRecord
  editingId.value = plan.id
  form.caseId = plan.caseId
  form.planDate = plan.planDate
  form.purpose = plan.purpose
  form.status = plan.status
  dialogOpen.value = true
}

async function savePlan(): Promise<void> {
  if (!form.caseId || !form.planDate || !form.purpose.trim()) {
    ElMessage.warning('请填写商机、日期和拜访目的')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      await planApi.update(editingId.value, {
        planDate: form.planDate,
        purpose: form.purpose.trim(),
        status: form.status,
      })
      ElMessage.success('拜访计划已更新')
    } else {
      await planApi.create({
        caseId: form.caseId,
        planDate: form.planDate,
        purpose: form.purpose.trim(),
        status: form.status,
      })
      ElMessage.success('拜访计划已创建')
    }
    dialogOpen.value = false
    await loadPlans()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  } finally {
    saving.value = false
  }
}

async function markDone(row: Record<string, unknown>): Promise<void> {
  const plan = row as unknown as PlanRecord
  try {
    await planApi.update(plan.id, { status: 'done' })
    ElMessage.success('已标记为完成')
    await loadPlans()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '更新失败')
  }
}

async function removePlan(row: Record<string, unknown>): Promise<void> {
  const plan = row as unknown as PlanRecord
  try {
    await ElMessageBox.confirm(
      `确定删除「${plan.displayName ?? plan.caseId}」的这条拜访计划吗？`,
      '删除计划',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await planApi.remove(plan.id)
    ElMessage.success('已删除')
    await loadPlans()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '删除失败')
  }
}

function openCase(caseId: string): void {
  router.push(`/opportunities/${caseId}/risks`)
}

function statusLabel(status: string): string {
  return STATUS_LABELS[status as PlanStatus] ?? status
}

function statusType(status: string): 'warning' | 'success' | 'info' {
  return STATUS_TYPES[status as PlanStatus] ?? 'info'
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h1 class="page-title">拜访计划</h1>
      <p class="page-subtitle">把下一次拜访安排到具体商机和日期，跟进时直接回到商机详情</p>
    </div>

    <el-alert
      v-if="!enabled"
      class="plan-alert"
      type="warning"
      :closable="false"
      show-icon
      title="拜访计划需要数据服务"
      description="请启动 PostgreSQL 与数据服务 8790，并使用 VITE_USE_MOCK=false 打开前端。"
    />

    <div class="card card-pad">
      <div class="toolbar plan-toolbar">
        <el-radio-group v-model="filter" size="small">
          <el-radio-button value="all">全部</el-radio-button>
          <el-radio-button value="planned">计划中 {{ plannedCount }}</el-radio-button>
          <el-radio-button value="done">已完成 {{ doneCount }}</el-radio-button>
          <el-radio-button value="cancelled">已取消</el-radio-button>
        </el-radio-group>
        <span class="spacer"></span>
        <el-button type="primary" :icon="Plus" :disabled="!enabled" @click="openCreate">
          新建拜访计划
        </el-button>
      </div>

      <div v-if="error" class="plan-error">{{ error }}</div>

      <el-table
        v-loading="loading"
        :data="filtered"
        stripe
        row-key="id"
        empty-text="还没有拜访计划，点击右上角新建一条"
      >
        <el-table-column prop="planDate" label="拜访日期" width="120" />
        <el-table-column label="商机" min-width="220">
          <template #default="{ row }">
            <div class="case-name">{{ row.displayName ?? row.caseId }}</div>
            <div class="muted small">{{ row.caseId }}</div>
          </template>
        </el-table-column>
        <el-table-column label="客户" min-width="140">
          <template #default="{ row }">{{ row.customer ?? '—' }}</template>
        </el-table-column>
        <el-table-column prop="purpose" label="拜访目的" min-width="260" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="light">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openCase(row.caseId)">查看商机</el-button>
            <el-button link @click="openEdit(row)">编辑</el-button>
            <el-button v-if="row.status === 'planned'" link @click="markDone(row)">
              完成
            </el-button>
            <el-button type="danger" link @click="removePlan(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="footnote">
        <span class="muted small">
          共 {{ plans.length }} 条计划；计划保存在 PostgreSQL，刷新和换会话都不会丢。
        </span>
      </div>
    </div>

    <el-dialog
      v-model="dialogOpen"
      :title="editingId ? '编辑拜访计划' : '新建拜访计划'"
      width="520px"
    >
      <el-form label-width="88px">
        <el-form-item label="关联商机" required>
          <el-select v-model="form.caseId" filterable style="width: 100%">
            <el-option
              v-for="item in selectableCases"
              :key="item.caseId"
              :label="item.displayName ?? item.caseId"
              :value="item.caseId"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="拜访日期" required>
          <el-date-picker
            v-model="form.planDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择日期"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="拜访目的" required>
          <el-input
            v-model="form.purpose"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="例如：确认预算审批进度与最终决策人"
          />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width: 100%">
            <el-option label="计划中" value="planned" />
            <el-option label="已完成" value="done" />
            <el-option label="已取消" value="cancelled" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="savePlan">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.plan-alert {
  margin-bottom: 16px;
}

.plan-toolbar {
  flex-wrap: wrap;
}

.case-name {
  color: var(--text-primary);
  font-weight: 600;
}

.plan-error {
  margin-bottom: 12px;
  padding: 8px 10px;
  border-radius: 6px;
  background: #fdf2f3;
  color: #8f1d24;
  font-size: 12px;
}

.footnote {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}
</style>
