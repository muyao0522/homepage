<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useCaseStore } from '@/stores/case'
import StageBadge from '@/components/StageBadge.vue'
import { STAGES } from '@/types/domain'
import { isDbCase, opportunityApi } from '@/api/opportunities'
import { deleteCustomCase, isCustomCase, updateCustomCaseMeta } from '@/mocks/customCases'

const router = useRouter()
const caseStore = useCaseStore()

const keyword = ref('')
const stage = ref('')

const editOpen = ref(false)
const editCaseId = ref('')
const editName = ref('')
const editCustomer = ref('')
const saving = ref(false)

const filtered = computed(() =>
  caseStore.cases.filter((item) => {
    const kw = keyword.value.trim()
    const matchKeyword =
      !kw ||
      item.caseId.includes(kw) ||
      (item.displayName ?? '').includes(kw) ||
      (item.customer ?? '').includes(kw)
    const matchStage = !stage.value || item.latestStage === stage.value
    return matchKeyword && matchStage
  }),
)

const totalVisits = computed(() => caseStore.cases.reduce((sum, item) => sum + item.seqCount, 0))

function reset(): void {
  keyword.value = ''
  stage.value = ''
}

function openCase(caseId: string): void {
  router.push(`/opportunities/${caseId}/risks`)
}

/** 数据库商机和本地自定义商机可编辑/删除；演示与官方案例只读。 */
function manageable(caseId: string): boolean {
  return isDbCase(caseId) || isCustomCase(caseId)
}

function openEdit(caseId: string, displayName?: string, customer?: string): void {
  if (!manageable(caseId)) return
  editCaseId.value = caseId
  editName.value = displayName ?? ''
  editCustomer.value = customer ?? ''
  editOpen.value = true
}

async function saveEdit(): Promise<void> {
  const caseId = editCaseId.value
  if (!caseId) return
  const displayName = editName.value.trim()
  if (!displayName) {
    ElMessage.warning('商机名称不能为空')
    return
  }
  saving.value = true
  try {
    if (isDbCase(caseId)) {
      await opportunityApi.updateOpportunity(caseId, displayName, editCustomer.value.trim())
    } else {
      updateCustomCaseMeta(caseId, {
        displayName,
        customer: editCustomer.value.trim(),
      })
    }
    await caseStore.loadCases(true)
    editOpen.value = false
    ElMessage.success('商机信息已更新')
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  } finally {
    saving.value = false
  }
}

async function removeCase(caseId: string, displayName?: string): Promise<void> {
  if (!manageable(caseId)) return
  const name = displayName || caseId
  const ok = window.confirm(
    `确定删除商机「${name}」吗？相关拜访记录和拜访计划会一并删除，此操作不可恢复。`,
  )
  if (!ok) return
  try {
    if (isDbCase(caseId)) {
      await opportunityApi.deleteOpportunity(caseId)
    } else {
      deleteCustomCase(caseId)
    }
    await caseStore.loadCases(true)
    ElMessage.success('商机已删除')
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '删除失败')
  }
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h1 class="page-title">我的商机</h1>
      <p class="page-subtitle">统一管理商机轨迹，查看阶段与风险分析入口</p>
      <div class="stat-row">
        <span class="stat-chip"
          >共 <b>{{ caseStore.cases.length }}</b> 个商机</span
        >
        <span class="stat-chip"
          >累计 <b>{{ totalVisits }}</b> 次拜访</span
        >
      </div>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-input
          v-model="keyword"
          placeholder="搜索商机、客户或案例 ID"
          clearable
          style="width: 240px"
        >
          <template #prefix
            ><el-icon><Search /></el-icon
          ></template>
        </el-input>
        <el-select v-model="stage" placeholder="阶段：全部" clearable style="width: 150px">
          <el-option v-for="item in STAGES" :key="item" :label="item" :value="item" />
        </el-select>
        <el-button @click="reset">重置</el-button>
        <span class="spacer"></span>
        <el-button type="primary" @click="router.push('/cases/new')">+ 新建商机</el-button>
      </div>

      <el-table :data="filtered" stripe row-key="caseId">
        <el-table-column label="商机" min-width="220">
          <template #default="{ row }">
            <div class="case-name">
              {{ row.displayName ?? row.caseId }}
              <span v-if="isDbCase(row.caseId)" class="tag-demo demo-inline">数据库</span>
              <span v-else-if="isCustomCase(row.caseId)" class="tag-demo demo-inline">本地</span>
              <span v-else-if="row.demoMeta" class="tag-demo demo-inline">演示</span>
            </div>
            <div class="muted small">{{ row.caseId }}</div>
          </template>
        </el-table-column>
        <el-table-column label="客户" min-width="150">
          <template #default="{ row }">
            <span>{{ row.customer ?? '—' }}</span>
            <span v-if="row.demoMeta" class="tag-demo demo-inline">演示</span>
          </template>
        </el-table-column>
        <el-table-column label="当前阶段" min-width="120">
          <template #default="{ row }"><StageBadge :stage="row.latestStage" /></template>
        </el-table-column>
        <el-table-column prop="seqCount" label="轨迹条数" width="100" align="right" />
        <el-table-column label="日期范围" min-width="190">
          <template #default="{ row }">
            <span class="muted small">{{ row.firstDate }} → {{ row.lastDate }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button type="primary" link @click="openCase(row.caseId)">查看商机</el-button>
              <template v-if="manageable(row.caseId)">
                <el-button
                  type="primary"
                  link
                  @click="openEdit(row.caseId, row.displayName, row.customer)"
                >
                  编辑
                </el-button>
                <el-button type="danger" link @click="removeCase(row.caseId, row.displayName)">
                  删除
                </el-button>
              </template>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div class="footnote">
        <span class="tag-demo">数据源</span>
        <span class="muted small"
          >共
          {{ filtered.length }}
          个商机；数据库商机可在列表中编辑或删除，演示案例只读，商机名称与客户用于展示。</span
        >
      </div>
    </div>

    <el-dialog v-model="editOpen" title="编辑商机" width="460px">
      <el-form label-width="80px">
        <el-form-item label="商机名称">
          <el-input v-model="editName" placeholder="商机名称" maxlength="120" show-word-limit />
        </el-form-item>
        <el-form-item label="客户">
          <el-input v-model="editCustomer" placeholder="客户名称" maxlength="120" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.case-name {
  color: var(--text-primary);
  font-weight: 600;
}

.stat-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.stat-chip {
  padding: 4px 12px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.72);
  border: 1px solid rgba(108, 91, 246, 0.16);
  color: var(--text-secondary);
  font-size: 13px;
}

.stat-chip b {
  color: var(--brand-deep);
  font-family: var(--font-num);
  font-size: 15px;
}

.demo-inline {
  margin-left: 6px;
  font-size: 10px;
}

.row-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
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
