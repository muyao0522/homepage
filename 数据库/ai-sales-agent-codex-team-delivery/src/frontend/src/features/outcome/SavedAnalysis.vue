<script setup lang="ts">
import { ref, watch } from 'vue'
import { z } from 'zod'
import { agentBOutcomeSchema } from '@/api/agentBSchemas'
import { riskSnapshotSchema } from '@/api/schemas'
import { retrySavedOpportunityAnalysis } from '@/api/savedVisits'
import { RISK_KEYS, RISK_LABELS } from '@/types/domain'
import { formatPercent } from '@/utils/format'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import RiskStatusTag from '@/components/RiskStatusTag.vue'

const props = defineProps<{ caseId: string; seq: number; retryPending?: boolean }>()
const emit = defineEmits<{ resolved: [] }>()
const savedSchema = z.object({
  ok: z.literal(true),
  data: z.object({
    snapshot: riskSnapshotSchema,
    report: z.object({
      outcome: agentBOutcomeSchema,
      strategies: z.array(z.object({ title: z.string(), what_first: z.string() })),
    }),
  }),
})

const saved = ref<z.infer<typeof savedSchema>['data'] | null>(null)
const status = ref<'loading' | 'empty' | 'error' | 'ready'>('loading')
const attempt = ref(0)
const retrying = ref(false)
const retryError = ref('')

async function retryAnalysis(): Promise<void> {
  if (retrying.value) return
  retryError.value = ''
  retrying.value = true
  try {
    await retrySavedOpportunityAnalysis(props.caseId, props.seq)
    attempt.value++
    emit('resolved')
  } catch (error) {
    retryError.value = error instanceof Error ? error.message : '分析尚未完成'
  } finally {
    retrying.value = false
  }
}

watch(
  () => [props.caseId, props.seq, attempt.value] as const,
  async ([caseId, seq], _, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    saved.value = null
    status.value = 'loading'
    try {
      const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/analysis?seq=${seq}`, {
        signal: controller.signal,
      })
      const body = await response.json()
      if (controller.signal.aborted) return
      if (response.status === 404 && body?.error?.code === 'ANALYSIS_NOT_FOUND') {
        status.value = 'empty'
        return
      }
      if (!response.ok) throw new Error('历史分析查询失败')
      const { data } = savedSchema.parse(body)
      if (
        data.snapshot.case_id !== caseId ||
        data.snapshot.seq !== seq ||
        data.report.outcome.case_id !== caseId ||
        data.report.outcome.seq !== seq
      ) {
        throw new Error('历史分析与当前跟进不匹配')
      }
      saved.value = data
      status.value = 'ready'
    } catch {
      if (!controller.signal.aborted) status.value = 'error'
    }
  },
  { immediate: true },
)
</script>

<template>
  <section class="saved-analysis">
    <h3>已保存的分析</h3>
    <p v-if="status === 'loading'" role="status">正在读取历史分析…</p>
    <div v-else-if="status === 'empty'">
      <p role="status">{{ retryPending ? '待分析' : '这次跟进暂无已保存的分析。' }}</p>
      <el-button v-if="retryPending" size="small" :loading="retrying" @click="retryAnalysis">
        重试分析
      </el-button>
      <p v-if="retryError" role="alert">{{ retryError }}</p>
    </div>
    <div v-else-if="status === 'error'" role="alert">
      历史分析加载失败。
      <el-button size="small" @click="attempt++">重试</el-button>
    </div>
    <template v-else-if="saved">
      <p>
        预测结局 <strong>{{ saved.report.outcome.pred_outcome }}</strong>
        <template v-if="saved.report.outcome.prob_win !== undefined">
          · 赢单概率 <strong>{{ formatPercent(saved.report.outcome.prob_win) }}</strong>
        </template>
      </p>
      <ul class="risk-list" aria-label="风险快照">
        <li v-for="key in RISK_KEYS" :key="key">
          {{ RISK_LABELS[key] }}
          <RiskStatusTag :status="saved.snapshot.risks[key].status" />
          <RiskLevelTag :level="saved.snapshot.risks[key].level" />
        </li>
      </ul>
      <ol aria-label="策略建议">
        <li v-for="(strategy, index) in saved.report.strategies" :key="index">
          <strong>{{ strategy.title }}</strong> {{ strategy.what_first }}
        </li>
      </ol>
    </template>
  </section>
</template>

<style scoped>
.saved-analysis {
  padding: 16px;
  margin-bottom: 16px;
  border: 1px solid var(--border, #e8eaf2);
  border-radius: 12px;
}

.saved-analysis h3 {
  margin: 0;
  font-size: 16px;
}

.risk-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding: 0;
  list-style: none;
}

.risk-list li {
  display: flex;
  align-items: center;
  gap: 6px;
}
</style>
