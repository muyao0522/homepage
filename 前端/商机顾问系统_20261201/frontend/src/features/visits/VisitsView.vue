<script setup lang="ts">
import { useCaseStore } from '@/stores/case'

const caseStore = useCaseStore()

const plans = [
  {
    date: '2026-11-25',
    caseId: caseStore.cases[0]?.caseId ?? 'case_01',
    purpose: '确认预算审批进度与决策链',
    status: '即将拜访',
  },
  {
    date: '2026-11-27',
    caseId: caseStore.cases[2]?.caseId ?? 'case_03',
    purpose: '补充竞品对比与技术验证材料',
    status: '已制定',
  },
  {
    date: '2026-12-02',
    caseId: caseStore.cases[4]?.caseId ?? 'case_05',
    purpose: '阶段复盘与下一阶段计划',
    status: '计划中',
  },
]
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h1 class="page-title">拜访计划</h1>
      <p class="page-subtitle">制定并管理客户拜访计划，把策略落到下一次行动</p>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <span class="chip">我的计划</span>
        <span class="chip">历史拜访</span>
        <span class="spacer"></span>
        <el-button type="primary" disabled title="演示版暂不支持">+ 新建拜访计划</el-button>
      </div>

      <el-table :data="plans" stripe>
        <el-table-column prop="date" label="拜访日期" width="130" />
        <el-table-column prop="caseId" label="关联案例" width="120" />
        <el-table-column prop="purpose" label="拜访目的" min-width="280" />
        <el-table-column label="计划状态" width="120">
          <template #default="{ row }">
            <span class="chip">{{ row.status }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120" fixed="right">
          <template #default>
            <el-button type="primary" link disabled>查看提纲</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="footnote">
        <span class="tag-demo">演示页面</span>
        <span class="muted small">拜访计划为静态演示数据，不参与风险分析。</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.footnote {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}
</style>
