<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { FolderOpened, TrendCharts, DataLine } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import { useAnalysisStore } from '@/stores/analysis'
import StageBadge from '@/components/StageBadge.vue'

const router = useRouter()
const caseStore = useCaseStore()
const analysisStore = useAnalysisStore()

const totalSeqs = computed(() => caseStore.cases.reduce((sum, item) => sum + item.seqCount, 0))
const analyzedCount = computed(() => (analysisStore.bundle ? 1 : 0))

function openCase(caseId: string): void {
  router.push(`/opportunities/${caseId}/risks`)
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h1 class="page-title">今日工作台</h1>
      <p class="page-subtitle">聚焦高价值商机，先看清事实，再决定下一步</p>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-icon">
          <el-icon><FolderOpened /></el-icon>
        </div>
        <div>
          <div class="stat-label">可分析案例</div>
          <div class="stat-value">{{ caseStore.cases.length }} <span class="unit">个</span></div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon">
          <el-icon><DataLine /></el-icon>
        </div>
        <div>
          <div class="stat-label">轨迹总条数</div>
          <div class="stat-value">{{ totalSeqs }} <span class="unit">条</span></div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon">
          <el-icon><TrendCharts /></el-icon>
        </div>
        <div>
          <div class="stat-label">当前分析快照</div>
          <div class="stat-value">
            {{ analysisStore.bundle ? `第 ${caseStore.selectedSeq} 条记录` : '未分析' }}
          </div>
        </div>
      </div>
    </div>

    <div class="card card-pad">
      <h2 class="card-title">案例轨迹</h2>
      <el-table :data="caseStore.cases" stripe row-key="caseId">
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
          <template #default="{ row }">
            <StageBadge :stage="row.latestStage" />
          </template>
        </el-table-column>
        <el-table-column prop="seqCount" label="轨迹条数" width="100" align="right" />
        <el-table-column label="日期范围" min-width="190">
          <template #default="{ row }">
            <span class="muted small">{{ row.firstDate }} → {{ row.lastDate }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openCase(row.caseId)">查看轨迹</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="footnote">
        <span class="tag-demo">Mock 数据</span>
        <span class="muted small"
          >商机名称与客户为演示元数据；分析结果为前端规则 Mock，不代表最终模型效果。</span
        >
        <span class="muted small"
          >已分析案例：{{ analyzedCount }} / {{ caseStore.cases.length }}</span
        >
      </div>
    </div>
  </div>
</template>

<style scoped>
.unit {
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 400;
}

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
