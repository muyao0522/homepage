import dayjs from 'dayjs'
import type { ChangeEvent, FeatureRecord, StageName } from '@/types/domain'
import type { ChatDraft, OutcomeCardPayload, RiskCardPayload } from '@/types/chat'

const TITLE_MAX = 18

export function deriveTitle(text: string): string {
  const clean = text
    .replace(/^(新建商机|新建拜访|追加拜访|新建|追加)[：:，,\s]*/, '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!clean) return '新对话'
  return clean.length > TITLE_MAX ? `${clean.slice(0, TITLE_MAX)}…` : clean
}

export function buildMockDraft(
  text: string,
  hasCase: boolean,
  currentStage: StageName = '需求确认',
): ChatDraft {
  const clean = text.trim()
  const wantsVisit = /(追加|再拜访|又拜访|再次拜访|跟进|补充拜访)/.test(clean)
  const intent: ChatDraft['intent'] = wantsVisit && hasCase ? 'new_visit' : 'new_opportunity'
  const nameMatch = clean.match(/(?:商机|项目)[：:]\s*([^\s，,。；;]+)/)
  const customerMatch = clean.match(/客户[：:]\s*([^\s，,。；;]+)/)
  const displayName = nameMatch?.[1] ?? deriveTitle(clean)
  const customer = customerMatch?.[1] ?? '待补充'
  const missing: string[] = []

  if (clean.length < 8 && !nameMatch && !customerMatch) {
    missing.push('请补充客户或商机名称')
  }
  if (!/(预算|决策|竞争|时间|关系|拜访|沟通|反馈|需求|采购|批|风险|进度)/.test(clean)) {
    missing.push('请补充本次拜访的具体变化（预算/决策链/竞争/时间/关系）')
  }

  const evidence = clean || '（未填写）'
  const changes: ChangeEvent[] = [
    {
      field: 'custom.note',
      label: '对话记录',
      old: null,
      new: evidence,
      evidence,
    },
  ]
  const stage = hasCase ? currentStage : '需求确认'

  return {
    intent,
    displayName,
    customer,
    date: dayjs().format('YYYY-MM-DD'),
    stageBefore: stage,
    stageAfter: stage,
    changes,
    newFacts: clean ? [clean] : [],
    missing,
  }
}

export function buildMockFeature(
  caseId: string,
  seq: number,
  afterVisit: number,
  draft: ChatDraft,
  stageBefore: StageName,
): FeatureRecord {
  return {
    case_id: caseId,
    seq,
    after_visit: afterVisit,
    date: draft.date,
    stage_before: stageBefore,
    stage_after: draft.stageAfter,
    stage_changed: stageBefore !== draft.stageAfter,
    changes: draft.changes,
    new_facts: draft.newFacts,
    cadence: {
      days_since_last_change: 0,
      days_since_first: 0,
      changes_count: draft.changes.length,
    },
  }
}

export const MOCK_RISK: RiskCardPayload = {
  topRisk: 'budget',
  risks: [
    {
      key: 'budget',
      label: '预算',
      status: 'present',
      level: 'high',
      claim: '预算时间未确认，存在延期风险',
    },
    {
      key: 'decision_chain',
      label: '决策链',
      status: 'uncertain',
      level: 'medium',
      claim: '最终决策人尚未确认',
    },
    {
      key: 'competition',
      label: '竞争',
      status: 'uncertain',
      level: 'medium',
      claim: '竞品信息不足',
    },
    {
      key: 'timeline',
      label: '时间进度',
      status: 'present',
      level: 'medium',
      claim: '客户希望 Q1 前完成',
    },
    {
      key: 'relationship',
      label: '客户关系',
      status: 'absent',
      level: 'low',
      claim: '关键人保持沟通',
    },
  ],
}

export const MOCK_OUTCOME: OutcomeCardPayload = {
  predOutcome: '延期',
  probWin: 0.42,
  confidence: 'medium',
  drivers: ['预算：present / high', '时间进度：present / medium'],
}
