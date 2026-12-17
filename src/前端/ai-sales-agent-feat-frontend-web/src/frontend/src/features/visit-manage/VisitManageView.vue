<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Plus } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import { deleteCustomVisit, getCustomCase } from '@/mocks/customCases'
import { isDbCase, opportunityApi } from '@/api/opportunities'
import type { FeatureRecord } from '@/types/domain'

const route = useRoute()
const router = useRouter()
const caseStore = useCaseStore()

const caseId = computed(() => String(route.params.caseId ?? ''))
const mode = ref<'db' | 'local' | 'readonly'>('readonly')
const displayName = ref('')
const features = ref<FeatureRecord[]>([])
const loading = ref(false)
const error = ref('')

async function load(): Promise<void> {
  const id = caseId.value
  loading.value = true
  error.value = ''
  try {
    if (isDbCase(id)) {
      await caseStore.loadCases()
      mode.value = 'db'
      displayName.value = caseStore.cases.find((item) => item.caseId === id)?.displayName ?? id
      features.value = (await opportunityApi.visits(id)).sort((a, b) => a.seq - b.seq)
    } else {
      const custom = getCustomCase(id)
      if (custom) {
        mode.value = 'local'
        displayName.value = custom.displayName
        features.value = [...custom.features].sort((a, b) => a.seq - b.seq)
      } else {
        mode.value = 'readonly'
        displayName.value = id
        features.value = []
      }
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '拜访列表加载失败'
    features.value = []
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(caseId, () => {
  void load()
})

function editVisit(seq: number): void {
  void router.push(`/opportunities/${caseId.value}/visits/${seq}/edit`)
}

function evidenceCount(feature: FeatureRecord): number {
  return feature.changes.filter((item) => item.evidence).length
}

function addVisit(): void {
  void router.push(`/opportunities/${caseId.value}/visits/new`)
}

async function removeVisit(seq: number, date: string): Promise<void> {
  const tip =
    mode.value === 'db' ? '删除后会触发重新分析，后续 seq 会重新编号。' : '删除后 seq 会重新编号。'
  if (!window.confirm(`确定删除第 ${seq} 次拜访（${date}）吗？${tip}`)) return
  try {
    if (mode.value === 'db') {
      await opportunityApi.deleteVisit(caseId.value, seq)
      await opportunityApi.waitForReanalysis(caseId.value)
      await caseStore.loadCases(true)
      const remaining = (await opportunityApi.visits(caseId.value)).sort((a, b) => a.seq - b.seq)
      if (!remaining.length) {
        await router.push('/opportunities')
        return
      }
      features.value = remaining
    } else {
      deleteCustomVisit(caseId.value, seq)
      await caseStore.loadCases(true)
      if (!getCustomCase(caseId.value)) {
        await router.push('/opportunities')
        return
      }
      await load()
    }
  } catch (err) {
    window.alert(err instanceof Error ? err.message : '删除失败')
  }
}

function back(): void {
  void router.push(`/opportunities/${caseId.value}/risks?at=${features.value.at(-1)?.seq ?? 1}`)
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div class="head-row">
        <div>
          <h1 class="page-title">拜访管理</h1>
          <p class="page-subtitle">{{ displayName || caseId }} · 共 {{ features.length }} 次拜访</p>
        </div>
        <div class="head-actions">
          <el-button v-if="mode !== 'readonly'" :icon="Plus" type="primary" @click="addVisit">
            新增拜访
          </el-button>
          <el-button @click="back">返回详情</el-button>
        </div>
      </div>
    </div>

    <div v-if="loading" class="section-card">
      <div class="empty-box">
        <strong>正在加载拜访记录…</strong>
      </div>
    </div>

    <div v-else-if="error" class="section-card">
      <div class="empty-box">
        <strong>加载失败</strong>
        <span>{{ error }}</span>
        <div style="margin-top: 12px">
          <el-button type="primary" @click="load">重试</el-button>
        </div>
      </div>
    </div>

    <div v-else-if="mode === 'readonly'" class="section-card">
      <div class="empty-box">
        <strong>该案例不可管理拜访</strong>
        <span>演示/官方案例为只读数据；数据库商机和本地自定义商机支持编辑或删除拜访。</span>
      </div>
    </div>

    <div v-else-if="!features.length" class="section-card">
      <div class="empty-box">
        <strong>该商机还没有拜访记录</strong>
        <span>新增一条拜访后，系统会自动生成新的风险与结局分析。</span>
      </div>
    </div>

    <div v-else class="section-card">
      <el-table :data="features" stripe>
        <el-table-column label="次数" width="80">
          <template #default="{ row }">第 {{ row.seq }} 次</template>
        </el-table-column>
        <el-table-column prop="date" label="拜访日期" width="120" />
        <el-table-column label="阶段" min-width="120">
          <template #default="{ row }">
            <span class="chip">{{ row.stage_after }}</span>
          </template>
        </el-table-column>
        <el-table-column label="变更" width="90" align="right">
          <template #default="{ row }">{{ row.changes.length }} 条</template>
        </el-table-column>
        <el-table-column label="证据" width="90" align="right">
          <template #default="{ row }">{{ evidenceCount(row as FeatureRecord) }} 条</template>
        </el-table-column>
        <el-table-column label="新事实" width="90" align="right">
          <template #default="{ row }">{{ row.new_facts.length }} 条</template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="editVisit(row.seq)">编辑</el-button>
            <el-button type="danger" link @click="removeVisit(row.seq, row.date)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="footnote">
        <span class="tag-demo">{{ mode === 'db' ? '数据库商机' : '本地商机' }}</span>
        <span class="muted small">
          {{
            mode === 'db'
              ? '修改或删除会写回 PostgreSQL，并自动触发重新分析。'
              : '只影响当前浏览器的本地数据。'
          }}
        </span>
      </div>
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

.head-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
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
