<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Search } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import StageBadge from '@/components/StageBadge.vue'
import { STAGES } from '@/types/domain'

const router = useRouter()
const caseStore = useCaseStore()

const keyword = ref('')
const stage = ref('')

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

function reset(): void {
  keyword.value = ''
  stage.value = ''
}

function openCase(caseId: string): void {
  router.push(`/opportunities/${caseId}/risks`)
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h1 class="page-title">我的商机</h1>
      <p class="page-subtitle">统一管理商机轨迹，查看阶段与风险分析入口</p>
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
              <span v-if="row.isCustom" class="tag-demo demo-inline">自定义</span>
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
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openCase(row.caseId)">查看商机</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="footnote">
        <span class="tag-demo">Mock 数据</span>
        <span class="muted small"
          >共 {{ filtered.length }} 个案例；商机名称与客户为演示元数据，案例 ID
          仍是官方数据主键。</span
        >
      </div>
    </div>
  </div>
</template>

<style scoped>
.case-name {
  color: var(--text-primary);
  font-weight: 600;
}

.demo-inline {
  margin-left: 6px;
  font-size: 10px;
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
