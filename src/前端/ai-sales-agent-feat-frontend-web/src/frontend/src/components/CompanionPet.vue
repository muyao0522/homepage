<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useChatStore } from '@/stores/chat'
import { USE_MOCK } from '@/api/client'
import { planApi } from '@/api/opportunities'
import mascotAvatar from '@/assets/mascot-avatar.png'
import mascotPet from '@/assets/mascot-pet.png'
import type { ChatMessage, NotificationCardPayload, RiskCardPayload } from '@/types/chat'

type PetState = 'idle' | 'ack' | 'thinking' | 'happy' | 'warning' | 'worried'
type PetPhase = 'idle' | 'ack' | 'thinking' | 'done'

const THINKING_TEXTS = [
  '正在判断是新建商机还是追加拜访…',
  '正在抽取预算、决策链、竞争等信息…',
  '正在整理风险与结局，马上好…',
]

const POS_KEY = 'sg_companion_pos'
const COLLAPSED_KEY = 'sg_companion_collapsed'
const MUTED_KEY = 'sg_companion_muted'
const INTRO_KEY = 'sg_companion_intro'

const router = useRouter()
const chatStore = useChatStore()

const pos = ref({ x: 0, y: 0 })
const collapsed = ref(false)
const muted = ref(false)
const menuOpen = ref(false)
const phase = ref<PetPhase>('idle')
const thinkingIndex = ref(0)
const doneText = ref('')
const doneTone = ref<PetState>('happy')
const tip = ref('')

let ackTimer: ReturnType<typeof setTimeout> | undefined
let thinkingTimer: ReturnType<typeof setInterval> | undefined
let doneTimer: ReturnType<typeof setTimeout> | undefined
let tipTimer: ReturnType<typeof setTimeout> | undefined
let introTimer: ReturnType<typeof setTimeout> | undefined
let requestStartIds = new Set<string>()
let requestStartedAt = 0

const state = computed<PetState>(() => {
  if (phase.value === 'ack') return 'ack'
  if (phase.value === 'thinking') return 'thinking'
  if (phase.value === 'done') return doneTone.value
  return 'idle'
})
const size = computed(() => (collapsed.value ? 48 : 160))
const posStyle = computed(() => ({ left: `${pos.value.x}px`, top: `${pos.value.y}px` }))
const menuDown = computed(() => pos.value.y < 300)
const phaseBubble = computed(() => {
  if (phase.value === 'ack') return '收到，我来看看这条信息…'
  if (phase.value === 'thinking') return THINKING_TEXTS[thinkingIndex.value] ?? ''
  if (phase.value === 'done') return doneText.value
  return ''
})
const bubbleText = computed(() => phaseBubble.value || tip.value)
const showBubble = computed(
  () => !muted.value && !menuOpen.value && !collapsed.value && Boolean(bubbleText.value),
)

function clampPosition(x: number, y: number): void {
  const margin = 8
  const maxX = Math.max(margin, window.innerWidth - size.value - margin)
  const maxY = Math.max(margin, window.innerHeight - size.value - margin)
  pos.value = {
    x: Math.min(Math.max(margin, x), maxX),
    y: Math.min(Math.max(margin, y), maxY),
  }
}

function saveFlag(key: string, value: boolean): void {
  localStorage.setItem(key, value ? '1' : '0')
}

function savePos(): void {
  localStorage.setItem(POS_KEY, JSON.stringify(pos.value))
}

function clearPhaseTimers(): void {
  if (ackTimer) clearTimeout(ackTimer)
  if (thinkingTimer) clearInterval(thinkingTimer)
  if (doneTimer) clearTimeout(doneTimer)
}

function startAck(): void {
  clearPhaseTimers()
  requestStartIds = new Set(chatStore.messages.map((item) => item.id))
  requestStartedAt = Date.now()
  doneText.value = ''
  thinkingIndex.value = 0
  phase.value = 'ack'
  ackTimer = setTimeout(() => {
    if (!chatStore.sending) return
    phase.value = 'thinking'
    thinkingIndex.value = 0
    thinkingTimer = setInterval(() => {
      thinkingIndex.value = (thinkingIndex.value + 1) % THINKING_TEXTS.length
    }, 1600)
  }, 800)
}

function summarize(messages: ChatMessage[]): { text: string; tone: PetState } {
  if (!messages.length) {
    return { text: '这次没成功，检查一下后端或模型再试试。', tone: 'worried' }
  }
  if (messages.some((item) => item.type === 'error_card')) {
    return { text: '这次没成功，看看上面的错误提示。', tone: 'worried' }
  }

  const risk = [...messages].reverse().find((item) => item.type === 'risk_card')
  let highRisk = false
  if (risk) {
    const payload = risk.payload as RiskCardPayload
    const top = payload.risks?.find((item) => item.key === payload.topRisk)
    highRisk = Boolean(top && (top.level === 'high' || top.level === 'critical'))
  }

  const notification = [...messages].reverse().find((item) => item.type === 'notification_card')
  if (notification) {
    const payload = notification.payload as NotificationCardPayload
    const base =
      payload.action === 'created_opportunity'
        ? `已创建商机「${payload.displayName}」，风险和结局已更新`
        : `已给「${payload.displayName}」追加第 ${payload.visitNo ?? ''} 次拜访`
    return {
      text: highRisk ? `${base}；不过有高风险，建议优先跟进` : base,
      tone: highRisk ? 'warning' : 'happy',
    }
  }
  if (messages.some((item) => item.type === 'clarification_card')) {
    return { text: '还需要补充一点信息，看看上面的问题。', tone: 'warning' }
  }
  if (messages.some((item) => item.type === 'assistant_text')) {
    return { text: '回答好了，详细内容在上面的回复里。', tone: 'happy' }
  }
  if (risk) {
    return {
      text: highRisk ? '风险分析出来了，这个商机有高风险。' : '风险分析出来了，看看上面的结果。',
      tone: highRisk ? 'warning' : 'happy',
    }
  }
  return { text: '处理好了。', tone: 'happy' }
}

function finishRequest(): void {
  clearPhaseTimers()
  const fresh = chatStore.messages.filter(
    (item) =>
      !requestStartIds.has(item.id) &&
      new Date(item.createdAt).getTime() >= requestStartedAt - 5000,
  )
  const result = summarize(fresh)
  doneText.value = result.text
  doneTone.value = result.tone
  phase.value = 'done'
  doneTimer = setTimeout(() => {
    phase.value = 'idle'
    doneText.value = ''
  }, 5000)
}

function setTip(text: string, ms = 7000): void {
  if (muted.value) return
  tip.value = text
  if (tipTimer) clearTimeout(tipTimer)
  tipTimer = setTimeout(() => {
    tip.value = ''
  }, ms)
}

function toggleMute(): void {
  muted.value = !muted.value
  saveFlag(MUTED_KEY, muted.value)
  if (muted.value) tip.value = ''
}

function collapse(): void {
  collapsed.value = true
  menuOpen.value = false
  saveFlag(COLLAPSED_KEY, true)
  clampPosition(pos.value.x, pos.value.y)
  savePos()
}

function expand(): void {
  collapsed.value = false
  saveFlag(COLLAPSED_KEY, false)
  clampPosition(pos.value.x, pos.value.y)
  savePos()
}

function toggleMenu(): void {
  if (collapsed.value) {
    expand()
    return
  }
  menuOpen.value = !menuOpen.value
}

let dragging = false
let moved = false
let startX = 0
let startY = 0
let originX = 0
let originY = 0

function onPointerDown(event: PointerEvent): void {
  if (event.button !== 0) return
  dragging = true
  moved = false
  startX = event.clientX
  startY = event.clientY
  originX = pos.value.x
  originY = pos.value.y
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent): void {
  if (!dragging) return
  const dx = event.clientX - startX
  const dy = event.clientY - startY
  if (Math.abs(dx) + Math.abs(dy) > 4) moved = true
  clampPosition(originX + dx, originY + dy)
}

function onPointerUp(event: PointerEvent): void {
  if (!dragging) return
  dragging = false
  ;(event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId)
  if (moved) savePos()
  else toggleMenu()
}

function onResize(): void {
  clampPosition(pos.value.x, pos.value.y)
  savePos()
}

function onDocumentPointerDown(event: PointerEvent): void {
  if (!menuOpen.value) return
  const target = event.target as HTMLElement | null
  if (!target?.closest('.companion')) menuOpen.value = false
}

function goChat(): void {
  const id = chatStore.activeSessionId
  menuOpen.value = false
  void router.push(id ? `/chat/${id}` : '/chat')
}

function goNewCase(): void {
  menuOpen.value = false
  void router.push('/cases/new')
}

function goVisits(): void {
  menuOpen.value = false
  void router.push('/visits')
}

function goRisk(): void {
  const caseId = chatStore.activeSession?.caseId
  menuOpen.value = false
  void router.push(caseId ? `/opportunities/${caseId}/risks` : '/opportunities')
}

function isoDate(offset = 0): string {
  const day = new Date()
  day.setDate(day.getDate() + offset)
  const month = String(day.getMonth() + 1).padStart(2, '0')
  const date = String(day.getDate()).padStart(2, '0')
  return `${day.getFullYear()}-${month}-${date}`
}

async function loadPlanTip(): Promise<void> {
  if (USE_MOCK) return
  try {
    const plans = await planApi.list()
    const active = plans.filter((item) => item.status === 'planned')
    const today = active.filter((item) => item.planDate === isoDate(0)).length
    const tomorrow = active.filter((item) => item.planDate === isoDate(1)).length
    if (today > 0) setTip(`今天有 ${today} 条拜访计划，别忘了跟进`)
    else if (tomorrow > 0) setTip(`明天有 ${tomorrow} 条拜访计划`)
  } catch {
    // 后端未启动时静默忽略，不打扰用户。
  }
}

watch(
  () => chatStore.activeSessionId,
  () => {
    menuOpen.value = false
  },
)

watch(
  () => chatStore.sending,
  (sending) => {
    if (sending) startAck()
    else if (phase.value !== 'idle') finishRequest()
  },
)

onMounted(() => {
  const saved = localStorage.getItem(POS_KEY)
  if (saved) {
    try {
      const parsed = JSON.parse(saved) as { x?: number; y?: number }
      if (typeof parsed.x === 'number' && typeof parsed.y === 'number') {
        pos.value = { x: parsed.x, y: parsed.y }
      }
    } catch {
      // 忽略损坏的本地位置。
    }
  } else {
    pos.value = { x: window.innerWidth - 188, y: window.innerHeight - 390 }
  }
  collapsed.value = localStorage.getItem(COLLAPSED_KEY) === '1'
  muted.value = localStorage.getItem(MUTED_KEY) === '1'
  clampPosition(pos.value.x, pos.value.y)

  window.addEventListener('resize', onResize)
  document.addEventListener('pointerdown', onDocumentPointerDown)

  introTimer = setTimeout(() => {
    if (!tip.value && !muted.value && !sessionStorage.getItem(INTRO_KEY)) {
      sessionStorage.setItem(INTRO_KEY, '1')
      setTip('需要记录商机或拜访时，点我。', 6000)
    }
  }, 2200)
  void loadPlanTip()
})

onBeforeUnmount(() => {
  clearPhaseTimers()
  if (tipTimer) clearTimeout(tipTimer)
  if (introTimer) clearTimeout(introTimer)
  window.removeEventListener('resize', onResize)
  document.removeEventListener('pointerdown', onDocumentPointerDown)
})
</script>

<template>
  <div v-if="!collapsed" class="companion" :style="posStyle">
    <div
      v-if="showBubble"
      class="pet-bubble"
      :class="{ 'is-below': menuDown }"
      :data-testid="'companion-bubble'"
    >
      {{ bubbleText }}
    </div>

    <div v-if="menuOpen" class="pet-menu" :class="{ 'is-below': menuDown }" @click.stop>
      <div class="pet-menu-head">
        <strong>智能伙伴</strong>
        <div class="pet-menu-tools">
          <button type="button" @click="toggleMute">{{ muted ? '取消静音' : '静音' }}</button>
          <button type="button" @click="collapse">收起</button>
        </div>
      </div>
      <button type="button" class="pet-action" @click="goChat">继续对话</button>
      <button type="button" class="pet-action" @click="goNewCase">新建商机</button>
      <button type="button" class="pet-action" @click="goVisits">拜访计划</button>
      <button type="button" class="pet-action" @click="goRisk">当前商机风险</button>
    </div>

    <div
      class="pet-shell"
      role="button"
      tabindex="0"
      aria-label="智能伙伴"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
      @keydown.enter.prevent="toggleMenu"
      @keydown.space.prevent="toggleMenu"
    >
      <span class="pet-glow" aria-hidden="true"></span>
      <span class="pet-shadow" aria-hidden="true"></span>
      <img
        class="pet-body"
        :class="`is-${state}`"
        :src="mascotPet"
        alt="智能伙伴"
        draggable="false"
      />
    </div>
  </div>

  <div v-else class="companion is-collapsed" :style="posStyle">
    <button type="button" class="pet-collapsed" aria-label="展开智能伙伴" @click="expand">
      <img :src="mascotAvatar" alt="智能伙伴" draggable="false" />
    </button>
  </div>
</template>

<style scoped>
.companion {
  position: fixed;
  z-index: 60;
  width: 160px;
  height: 160px;
}

.companion.is-collapsed {
  width: 48px;
  height: 48px;
}

.pet-shell {
  position: relative;
  width: 160px;
  height: 160px;
  cursor: grab;
  touch-action: none;
}

.pet-shell:active {
  cursor: grabbing;
}

.pet-glow {
  position: absolute;
  inset: -16px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(108, 91, 246, 0.24), transparent 65%);
  filter: blur(8px);
  animation: pet-glow 3s ease-in-out infinite;
  pointer-events: none;
}

.pet-shadow {
  position: absolute;
  bottom: 0;
  left: 50%;
  width: 100px;
  height: 16px;
  border-radius: 50%;
  background: radial-gradient(ellipse at center, rgba(31, 36, 48, 0.26), transparent 72%);
  filter: blur(3px);
  transform: translateX(-50%);
  animation: pet-shadow 3.2s ease-in-out infinite;
  pointer-events: none;
}

.pet-body {
  position: relative;
  width: 100%;
  height: 100%;
  object-fit: contain;
  filter: drop-shadow(0 14px 20px rgba(31, 36, 48, 0.2));
  animation: pet-float 3.2s ease-in-out infinite;
  user-select: none;
  pointer-events: none;
}

.pet-body.is-ack {
  animation: pet-ack 0.8s ease;
}

.pet-body.is-thinking {
  animation: pet-think 1.1s ease-in-out infinite;
}

.pet-body.is-happy {
  animation: pet-bounce 0.9s ease;
}

.pet-body.is-warning {
  animation: pet-shake 0.6s ease 2;
}

.pet-body.is-worried {
  animation: pet-worry 1.4s ease-in-out infinite;
}

.pet-bubble {
  position: absolute;
  right: 0;
  bottom: calc(100% + 10px);
  width: max-content;
  max-width: 240px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fff;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.6;
  box-shadow: 0 8px 22px rgba(31, 36, 48, 0.12);
}

.pet-bubble.is-below {
  top: calc(100% + 10px);
  bottom: auto;
}

.pet-menu {
  position: absolute;
  right: 0;
  bottom: calc(100% + 10px);
  width: 208px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: #fff;
  box-shadow: 0 16px 32px rgba(31, 36, 48, 0.16);
}

.pet-menu.is-below {
  top: calc(100% + 10px);
  bottom: auto;
}

.pet-menu-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
  font-size: 12px;
}

.pet-menu-tools {
  display: flex;
  gap: 6px;
}

.pet-menu-tools button {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-muted);
  font-size: 11px;
  cursor: pointer;
}

.pet-menu-tools button:hover {
  color: var(--brand-deep);
}

.pet-action {
  display: block;
  width: 100%;
  padding: 8px 6px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text-primary);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

.pet-action:hover {
  background: var(--brand-weak);
  color: var(--brand-deep);
}

.pet-collapsed {
  width: 48px;
  height: 48px;
  padding: 0;
  overflow: hidden;
  border: 1px solid rgba(108, 91, 246, 0.2);
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 8px 18px rgba(31, 36, 48, 0.16);
  cursor: pointer;
  animation: pet-float 3.2s ease-in-out infinite;
}

.pet-collapsed img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

@keyframes pet-float {
  0%,
  100% {
    transform: translateY(0);
  }

  50% {
    transform: translateY(-6px);
  }
}

@keyframes pet-glow {
  0%,
  100% {
    opacity: 0.5;
    transform: scale(0.96);
  }

  50% {
    opacity: 0.95;
    transform: scale(1.04);
  }
}

@keyframes pet-shadow {
  0%,
  100% {
    opacity: 0.75;
    transform: translateX(-50%) scaleX(1);
  }

  50% {
    opacity: 0.45;
    transform: translateX(-50%) scaleX(0.82);
  }
}

@keyframes pet-think {
  0%,
  100% {
    transform: translateY(0) rotate(-2deg);
  }

  50% {
    transform: translateY(-7px) rotate(2deg);
  }
}

@keyframes pet-ack {
  0%,
  100% {
    transform: translateY(0) rotate(0);
  }

  35% {
    transform: translateY(-4px) rotate(-2deg);
  }

  70% {
    transform: translateY(0) rotate(1deg);
  }
}

@keyframes pet-bounce {
  0% {
    transform: translateY(0) scale(1);
  }

  35% {
    transform: translateY(-10px) scale(1.06);
  }

  65% {
    transform: translateY(0) scale(0.98);
  }

  100% {
    transform: translateY(0) scale(1);
  }
}

@keyframes pet-shake {
  0%,
  100% {
    transform: rotate(0);
  }

  25% {
    transform: rotate(-5deg);
  }

  75% {
    transform: rotate(5deg);
  }
}

@keyframes pet-worry {
  0%,
  100% {
    transform: rotate(0);
  }

  50% {
    transform: rotate(4deg);
  }
}

@media (max-width: 900px) {
  .companion {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .pet-body,
  .pet-glow,
  .pet-shadow,
  .pet-collapsed {
    animation: none !important;
  }
}
</style>
