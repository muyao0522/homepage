<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import dayjs from 'dayjs'
import { Check, CircleCheckFilled, Loading } from '@element-plus/icons-vue'
import RiskStatusTag from '@/components/RiskStatusTag.vue'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import { OUTCOME_COLORS } from '@/types/domain'
import type {
  ChatMessage,
  ClarificationCardPayload,
  ErrorCardPayload,
  ExtractionCardPayload,
  NotificationCardPayload,
  OutcomeCardPayload,
  ProgressPayload,
  RiskCardPayload,
} from '@/types/chat'

const props = defineProps<{ message: ChatMessage }>()
const emit = defineEmits<{ continue: [] }>()
const router = useRouter()

const isUser = computed(() => props.message.role === 'user')
const time = computed(() => dayjs(props.message.createdAt).format('HH:mm'))
const progressPayload = computed(() => props.message.payload as ProgressPayload | undefined)
const extractionPayload = computed(() => props.message.payload as ExtractionCardPayload | undefined)
const clarificationPayload = computed(
  () => props.message.payload as ClarificationCardPayload | undefined,
)
const riskPayload = computed(() => props.message.payload as RiskCardPayload | undefined)
const outcomePayload = computed(() => props.message.payload as OutcomeCardPayload | undefined)
const notificationPayload = computed(
  () => props.message.payload as NotificationCardPayload | undefined,
)
const errorPayload = computed(() => props.message.payload as ErrorCardPayload | undefined)

const steps = ['识别意图', '抽取字段', '风险分析', '结局预测']
const confidenceLabels = { high: '高', medium: '中', low: '低' } as const

const outcomeColor = computed(() =>
  outcomePayload.value ? OUTCOME_COLORS[outcomePayload.value.predOutcome] : 'var(--text-primary)',
)

function openDetail(): void {
  if (!notificationPayload.value) return
  void router.push(notificationPayload.value.detailUrl)
}
</script>

<template>
  <div class="message" :class="isUser ? 'is-user' : 'is-assistant'">
    <template v-if="isUser">
      <div class="bubble user-bubble">
        <p class="text">{{ message.content }}</p>
      </div>
    </template>

    <div v-else class="assistant-wrap">
      <template v-if="message.type === 'assistant_text'">
        <div class="bubble assistant-bubble">
          <p class="text">{{ message.content }}</p>
        </div>
      </template>

      <template v-else-if="message.type === 'assistant_progress' && progressPayload">
        <div class="card mini-card" data-testid="progress-card">
          <div class="mini-head">
            <strong>处理进度</strong>
            <span class="chip">
              {{
                progressPayload.label === '已停止'
                  ? '已停止'
                  : `第 ${Math.min(progressPayload.step + 1, progressPayload.total)} / ${progressPayload.total} 步`
              }}
            </span>
          </div>
          <ol class="steps">
            <li
              v-for="(step, index) in steps"
              :key="step"
              :class="{
                done: progressPayload.step > index,
                active: progressPayload.step === index && progressPayload.label !== '已停止',
              }"
            >
              <span class="step-icon">
                <el-icon v-if="progressPayload.step > index"><Check /></el-icon>
                <el-icon
                  v-else-if="progressPayload.step === index && progressPayload.label !== '已停止'"
                  class="spin"
                >
                  <Loading />
                </el-icon>
              </span>
              <span>{{ step }}</span>
            </li>
          </ol>
        </div>
      </template>

      <template v-else-if="message.type === 'extraction_card' && extractionPayload">
        <div class="card mini-card" data-testid="extraction-card">
          <div class="mini-head">
            <strong>字段抽取</strong>
            <span class="chip">
              {{ extractionPayload.intent === 'new_visit' ? '追加拜访' : '新建商机' }}
            </span>
            <span class="chip">{{ extractionPayload.mock ? 'Mock' : '后端抽取' }}</span>
          </div>
          <div class="field-grid">
            <div>
              <span>商机</span><b>{{ extractionPayload.displayName }}</b>
            </div>
            <div>
              <span>客户</span><b>{{ extractionPayload.customer }}</b>
            </div>
            <div>
              <span>日期</span><b>{{ extractionPayload.date }}</b>
            </div>
            <div>
              <span>阶段</span>
              <b>{{ extractionPayload.stageBefore }} → {{ extractionPayload.stageAfter }}</b>
            </div>
            <div>
              <span>变更</span><b>{{ extractionPayload.changes.length }} 条</b>
            </div>
            <div>
              <span>新事实</span><b>{{ extractionPayload.newFacts.length }} 条</b>
            </div>
          </div>
          <blockquote v-if="extractionPayload.changes[0]?.evidence" class="quote">
            {{ extractionPayload.changes[0].evidence }}
          </blockquote>
          <p class="muted small">
            {{
              extractionPayload.mock
                ? '当前为本地模拟；开启后端后由编排后端自动抽取。'
                : '由编排后端自动抽取，并写入该商机最新拜访。'
            }}
          </p>
        </div>
      </template>

      <template v-else-if="message.type === 'risk_card' && riskPayload">
        <div class="card mini-card" data-testid="risk-card">
          <div class="mini-head">
            <strong>五类风险</strong>
            <span class="chip">{{ riskPayload.mock ? '本地兜底' : 'Agent A' }}</span>
          </div>
          <div class="risk-list">
            <div
              v-for="item in riskPayload.risks"
              :key="item.key"
              class="risk-row"
              :class="{ top: item.key === riskPayload.topRisk }"
            >
              <div class="risk-name">
                {{ item.label }}
                <span v-if="item.key === riskPayload.topRisk" class="chip">关键</span>
              </div>
              <div class="risk-tags">
                <RiskStatusTag :status="item.status" />
                <RiskLevelTag :level="item.level" />
              </div>
              <div class="risk-claim">{{ item.claim }}</div>
            </div>
          </div>
        </div>
      </template>

      <template v-else-if="message.type === 'outcome_card' && outcomePayload">
        <div class="card mini-card" data-testid="outcome-card">
          <div class="mini-head">
            <strong>结局预测</strong>
            <span class="chip">{{ outcomePayload.mock ? '本地兜底' : 'Agent B' }}</span>
          </div>
          <div class="outcome-main">
            <div class="outcome-label" :style="{ color: outcomeColor }">
              {{ outcomePayload.predOutcome }}
            </div>
            <div class="outcome-meta">
              <span
                >赢单概率 <b>{{ Math.round(outcomePayload.probWin * 100) }}%</b></span
              >
              <span class="chip">置信度 {{ confidenceLabels[outcomePayload.confidence] }}</span>
            </div>
          </div>
          <ul class="driver-list">
            <li v-for="driver in outcomePayload.drivers" :key="driver">{{ driver }}</li>
          </ul>
          <p class="muted small">
            {{
              outcomePayload.mock
                ? '当前为本地规则兜底；接入 Agent B 后为真实预测。'
                : '由 Agent B 生成结局预测。'
            }}
          </p>
        </div>
      </template>

      <template v-else-if="message.type === 'notification_card' && notificationPayload">
        <div class="card mini-card notification-card" data-testid="notification-card">
          <div class="notification-head">
            <el-icon class="notification-icon"><CircleCheckFilled /></el-icon>
            <div>
              <strong v-if="notificationPayload.action === 'created_opportunity'">
                已创建商机「{{ notificationPayload.displayName }}」
              </strong>
              <strong v-else>
                已为「{{ notificationPayload.displayName }}」追加第
                {{ notificationPayload.visitNo }} 次拜访
              </strong>
              <p class="muted small">
                {{
                  notificationPayload.mock
                    ? '风险分析与结局预测已生成；当前为本地 Mock 写入。'
                    : '风险分析与结局预测已生成，已写入商机与最新拜访。'
                }}
              </p>
            </div>
          </div>
          <div class="notification-actions">
            <el-button type="primary" size="small" @click="openDetail">查看详情</el-button>
            <el-button size="small" @click="emit('continue')">继续补充</el-button>
          </div>
        </div>
      </template>

      <template v-else-if="message.type === 'clarification_card' && clarificationPayload">
        <div class="card mini-card" data-testid="clarification-card">
          <div class="mini-head"><strong>还需要补充</strong></div>
          <ul class="question-list">
            <li v-for="question in clarificationPayload.questions" :key="question">
              {{ question }}
            </li>
          </ul>
          <el-button size="small" @click="emit('continue')">补充信息</el-button>
        </div>
      </template>

      <template v-else-if="message.type === 'error_card' && errorPayload">
        <div class="card mini-card error-card" data-testid="error-card">
          <div class="mini-head">
            <strong>处理失败</strong>
            <span class="chip">{{ errorPayload.code }}</span>
          </div>
          <p class="text">{{ errorPayload.message }}</p>
        </div>
      </template>
    </div>

    <div class="message-time">{{ time }}</div>
  </div>
</template>

<style scoped>
.message {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.is-user {
  align-items: flex-end;
}

.is-assistant {
  align-items: flex-start;
}

.assistant-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
  max-width: 640px;
}

.bubble {
  padding: 10px 14px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.7;
}

.user-bubble {
  max-width: 72%;
  border-bottom-right-radius: 4px;
  background: var(--brand);
  color: #fff;
}

.assistant-bubble {
  max-width: 72%;
  border: 1px solid var(--border);
  border-bottom-left-radius: 4px;
  background: #fff;
}

.text {
  margin: 0;
}

.message-time {
  color: var(--text-muted);
  font-size: 10px;
}

.mini-card {
  width: 100%;
  max-width: 640px;
  padding: 14px 16px;
}

.mini-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.mini-head strong {
  font-size: 14px;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;
}

.field-grid div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.field-grid span {
  color: var(--text-muted);
  font-size: 11px;
}

.field-grid b {
  font-size: 13px;
  font-weight: 600;
}

.steps {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.steps li {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-muted);
  font-size: 12px;
}

.steps li.done {
  color: var(--text-secondary);
}

.steps li.active {
  color: var(--brand-deep);
  font-weight: 600;
}

.step-icon {
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  border: 1px solid var(--border-strong);
  border-radius: 50%;
  font-size: 10px;
}

.steps li.done .step-icon {
  border-color: var(--risk-low);
  color: var(--risk-low);
}

.steps li.active .step-icon {
  border-color: var(--brand);
  color: var(--brand);
}

.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.risk-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.risk-row {
  display: grid;
  grid-template-columns: minmax(70px, 90px) auto;
  gap: 4px 8px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
}

.risk-row.top {
  border-color: rgba(229, 72, 77, 0.35);
  background: #fffafa;
}

.risk-name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
}

.risk-tags {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

.risk-claim {
  grid-column: 1 / -1;
  color: var(--text-secondary);
  font-size: 12px;
}

.outcome-main {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.outcome-label {
  font-size: 28px;
  font-weight: 700;
}

.outcome-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
  color: var(--text-secondary);
  font-size: 12px;
}

.driver-list {
  margin: 10px 0 0;
  padding-left: 18px;
  color: var(--text-secondary);
  font-size: 12px;
}

.notification-card {
  border-color: rgba(34, 160, 107, 0.3);
  background: #fbfefc;
}

.notification-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.notification-icon {
  flex: none;
  color: var(--risk-low);
  font-size: 22px;
}

.notification-actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
  padding-left: 32px;
}

.question-list {
  margin: 0 0 10px;
  padding-left: 18px;
  color: var(--text-secondary);
  font-size: 13px;
}

.error-card {
  border-color: rgba(229, 72, 77, 0.3);
  background: #fffafa;
}
</style>
