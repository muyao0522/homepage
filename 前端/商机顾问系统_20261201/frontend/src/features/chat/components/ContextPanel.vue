<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useCaseStore } from '@/stores/case'
import RiskStatusTag from '@/components/RiskStatusTag.vue'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import { OUTCOME_COLORS } from '@/types/domain'
import { chatBackend } from '@/api/chatBackend'
import type { ChatSession, OutcomeCardPayload, RiskCardPayload } from '@/types/chat'

const props = defineProps<{
  session?: ChatSession
  risk?: RiskCardPayload
  outcome?: OutcomeCardPayload
  messageCount: number
}>()

const router = useRouter()
const caseStore = useCaseStore()

const boundCase = computed(() =>
  caseStore.cases.find((item) => item.caseId === props.session?.caseId),
)
const topRisk = computed(() => props.risk?.risks.find((item) => item.key === props.risk?.topRisk))
const outcomeColor = computed(() =>
  props.outcome ? OUTCOME_COLORS[props.outcome.predOutcome] : 'var(--text-primary)',
)
</script>

<template>
  <aside class="context-panel">
    <div class="side-card">
      <h3 class="side-title">当前会话</h3>
      <div class="side-row">
        <span>标题</span><b>{{ session?.title ?? '新对话' }}</b>
      </div>
      <div class="side-row">
        <span>消息</span><b>{{ messageCount }} 条</b>
      </div>
      <div class="side-row">
        <span>绑定商机</span><b>{{ boundCase?.displayName ?? session?.caseId ?? '未绑定' }}</b>
      </div>
      <el-button
        v-if="boundCase"
        class="full-btn"
        size="small"
        @click="router.push(`/opportunities/${boundCase.caseId}/risks`)"
      >
        查看商机详情
      </el-button>
    </div>

    <div class="side-card">
      <h3 class="side-title">最近风险</h3>
      <template v-if="topRisk">
        <div class="context-risk-name">{{ topRisk.label }}</div>
        <div class="context-tags">
          <RiskStatusTag :status="topRisk.status" />
          <RiskLevelTag :level="topRisk.level" />
        </div>
        <p class="muted small">{{ topRisk.claim }}</p>
      </template>
      <p v-else class="muted small">发送一条商机或拜访记录后显示。</p>
    </div>

    <div class="side-card">
      <h3 class="side-title">最近结局</h3>
      <template v-if="outcome">
        <div class="context-outcome" :style="{ color: outcomeColor }">
          {{ outcome.predOutcome }}
        </div>
        <p class="muted small">
          赢单概率 {{ Math.round(outcome.probWin * 100) }}% · 置信度
          {{ outcome.confidence }}
        </p>
      </template>
      <p v-else class="muted small">结局预测生成后显示。</p>
    </div>

    <div class="side-card context-note">
      <span class="tag-demo">{{ chatBackend.enabled ? '后端编排' : 'M1 本地 Mock' }}</span>
      <p class="muted small">
        {{
          chatBackend.enabled
            ? '对话经编排后端解析并写入商机，风险与结局由 Agent A/B 或本地兜底生成。'
            : '当前对话流程在浏览器本地模拟；开启后端后由编排后端处理。'
        }}
      </p>
    </div>
  </aside>
</template>

<style scoped>
.context-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  overflow-y: auto;
}

.full-btn {
  width: 100%;
  margin-top: 10px;
}

.context-risk-name {
  margin-bottom: 6px;
  font-size: 15px;
  font-weight: 650;
}

.context-tags {
  display: flex;
  gap: 6px;
  margin-bottom: 8px;
}

.context-outcome {
  margin-bottom: 4px;
  font-size: 26px;
  font-weight: 700;
}

.context-note {
  border-style: dashed;
  background: #fbfcff;
}
</style>
