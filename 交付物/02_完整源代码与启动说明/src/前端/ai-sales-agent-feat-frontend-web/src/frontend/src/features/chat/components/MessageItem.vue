<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import dayjs from 'dayjs'
import { Check, CircleCheckFilled, CopyDocument, Document, Loading } from '@element-plus/icons-vue'
import RiskStatusTag from '@/components/RiskStatusTag.vue'
import RiskLevelTag from '@/components/RiskLevelTag.vue'
import { OUTCOME_COLORS } from '@/types/domain'
import mascotAvatar from '@/assets/mascot-avatar.png'
import type {
  ChatMessage,
  ClarificationCardPayload,
  ErrorCardPayload,
  ExtractionCardPayload,
  FileAttachmentPayload,
  NotificationCardPayload,
  OutcomeCardPayload,
  ProgressPayload,
  RiskCardPayload,
} from '@/types/chat'

const props = defineProps<{
  message: ChatMessage
  embedded?: boolean
  showTime?: boolean
}>()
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
const filePayload = computed(() =>
  props.message.type === 'user_file'
    ? (props.message.payload as FileAttachmentPayload | undefined)
    : undefined,
)

function prettySize(size?: number): string {
  if (!size) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

const steps = ['识别意图', '抽取字段', '风险分析', '结局预测']
const confidenceLabels = { high: '高', medium: '中', low: '低' } as const

const outcomeColor = computed(() =>
  outcomePayload.value ? OUTCOME_COLORS[outcomePayload.value.predOutcome] : 'var(--text-primary)',
)

/** 标明结局是 Agent B 大模型算的还是规则兜底，避免看起来像“假通过”。 */
const outcomeSourceLabel = computed(() => {
  const payload = outcomePayload.value
  if (!payload) return ''
  if (payload.mock) return '本地兜底'
  const source = payload.source ?? ''
  if (source.startsWith('hybrid')) return 'Agent B · 大模型'
  if (source === 'rule_fallback') return 'Agent B · 规则兜底'
  if (source === 'rule') return 'Agent B · 规则'
  return 'Agent B'
})

function openDetail(): void {
  if (!notificationPayload.value) return
  void router.push(notificationPayload.value.detailUrl)
}

/** 只有用户发出的文字消息才支持复制（文件消息复制文件名没有意义）。 */
const canCopy = computed(
  () => isUser.value && !filePayload.value && Boolean(props.message.content?.trim()),
)
const copied = ref(false)

function writeClipboard(text: string): Promise<void> | void {
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(text)
  const holder = document.createElement('textarea')
  holder.value = text
  holder.style.position = 'fixed'
  holder.style.opacity = '0'
  document.body.appendChild(holder)
  holder.select()
  document.execCommand('copy')
  document.body.removeChild(holder)
}

async function copyText(): Promise<void> {
  const text = props.message.content ?? ''
  if (!text) return
  try {
    await writeClipboard(text)
    copied.value = true
    window.setTimeout(() => {
      copied.value = false
    }, 1600)
  } catch {
    copied.value = false
  }
}
</script>

<template>
  <div class="message" :class="[isUser ? 'is-user' : 'is-assistant', { embedded }]">
    <template v-if="isUser">
      <div class="bubble user-bubble" :class="{ 'user-file-bubble': filePayload }">
        <div v-if="filePayload" class="user-file">
          <el-icon class="file-icon"><Document /></el-icon>
          <div class="file-meta">
            <span class="file-name">{{ filePayload.fileName }}</span>
            <span class="file-size">{{ prettySize(filePayload.size) }}</span>
          </div>
        </div>
        <p v-else class="text">{{ message.content }}</p>
      </div>
      <div v-if="canCopy || showTime !== false" class="user-foot">
        <button
          v-if="canCopy"
          type="button"
          class="copy-btn"
          :title="copied ? '已复制' : '复制这条消息'"
          @click="copyText"
        >
          <el-icon><CopyDocument /></el-icon>
          <span>{{ copied ? '已复制' : '复制' }}</span>
        </button>
        <span v-if="showTime !== false" class="message-time">{{ time }}</span>
      </div>
    </template>

    <div v-else class="assistant-row" :class="{ embedded }">
      <div v-if="!embedded" class="assistant-avatar">
        <img :src="mascotAvatar" alt="商机顾问助手" />
      </div>
      <div class="assistant-wrap">
        <template v-if="message.type === 'assistant_text'">
          <div class="bubble assistant-bubble">
            <p class="text">{{ message.content }}</p>
          </div>
        </template>

        <template v-else-if="message.type === 'assistant_typing'">
          <div class="typing-bubble" data-testid="assistant-typing">
            <span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span>
            <span>{{ message.content || '正在理解你的消息，请稍候…' }}</span>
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
              <span class="chip">{{ outcomeSourceLabel }}</span>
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
    </div>

    <div v-if="showTime !== false && !isUser" class="message-time">{{ time }}</div>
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

.assistant-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
}

.assistant-avatar {
  flex: none;
  width: 36px;
  height: 36px;
  margin-top: 2px;
  overflow: hidden;
  border-radius: 50%;
  border: 1px solid rgba(108, 91, 246, 0.18);
  background: #f7f8ff;
}

.assistant-avatar.placeholder {
  visibility: hidden;
}

.assistant-row.embedded {
  gap: 0;
}

.assistant-row.embedded .assistant-wrap {
  max-width: none;
}

/* 同一条 AI 回复内嵌进一张卡片：去掉每段自己的卡片样式，用虚线分隔。 */
.message.embedded .mini-card {
  width: 100%;
  max-width: none;
  padding: 14px 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.message.embedded + .message.embedded .mini-card {
  border-top: 1px dashed var(--border);
}

.message.embedded:first-child .mini-card {
  padding-top: 0;
}

.message.embedded:last-child .mini-card {
  padding-bottom: 0;
}

.assistant-avatar img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.assistant-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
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

.user-file-bubble {
  padding: 10px 12px;
}

.user-file {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.file-icon {
  flex-shrink: 0;
  font-size: 22px;
}

.file-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  text-align: left;
}

.file-name {
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}

.file-size {
  font-size: 11px;
  opacity: 0.78;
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

.typing-bubble {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: 12px;
  border-bottom-left-radius: 4px;
  background: #fff;
  color: var(--text-secondary);
  font-size: 13px;
}

.typing-dots {
  display: inline-flex;
  gap: 3px;
}

.typing-dots i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--brand);
  opacity: 0.3;
  animation: typing-bounce 1.2s infinite ease-in-out;
}

.typing-dots i:nth-child(2) {
  animation-delay: 0.15s;
}

.typing-dots i:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes typing-bounce {
  0%,
  80%,
  100% {
    opacity: 0.25;
    transform: translateY(0);
  }

  40% {
    opacity: 1;
    transform: translateY(-3px);
  }
}

.message-time {
  color: var(--text-muted);
  font-size: 10px;
}

.user-foot {
  display: flex;
  align-items: center;
  gap: 8px;
}

.copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 11px;
  cursor: pointer;
  opacity: 0.55;
  transition:
    color 0.15s ease,
    opacity 0.15s ease;
}

.copy-btn:hover {
  color: var(--brand-deep);
  opacity: 1;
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
