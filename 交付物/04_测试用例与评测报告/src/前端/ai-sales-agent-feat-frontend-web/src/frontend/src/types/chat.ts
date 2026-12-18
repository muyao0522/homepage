import type {
  ChangeEvent,
  OutcomeLabel,
  RiskKey,
  RiskLevel,
  RiskStatus,
  StageName,
} from '@/types/domain'

export type ChatRole = 'user' | 'assistant' | 'system'

export type ChatMessageType =
  | 'user_text'
  | 'user_file'
  | 'assistant_text'
  | 'assistant_typing'
  | 'assistant_progress'
  | 'extraction_card'
  | 'clarification_card'
  | 'risk_card'
  | 'outcome_card'
  | 'notification_card'
  | 'error_card'

export interface ChatSession {
  id: string
  title: string
  caseId?: string
  createdAt: string
  updatedAt: string
  lastMessage?: string
  pinned?: boolean
  unread?: boolean
}

export interface ChatMessage {
  id: string
  sessionId: string
  role: ChatRole
  type: ChatMessageType
  content?: string
  payload?: unknown
  createdAt: string
}

export type ChatIntent = 'new_opportunity' | 'new_visit' | 'query' | 'unknown'

export interface ChatDraft {
  intent: ChatIntent
  displayName: string
  customer: string
  date: string
  stageBefore: StageName
  stageAfter: StageName
  changes: ChangeEvent[]
  newFacts: string[]
  missing: string[]
}

export interface FileAttachmentPayload {
  fileName: string
  size: number
  mime?: string
}

export interface ProgressPayload {
  step: number
  total: number
  label: string
}

export interface ExtractionCardPayload extends ChatDraft {
  mock?: boolean
}

export interface ClarificationCardPayload {
  questions: string[]
}

export interface RiskCardItem {
  key: RiskKey
  label: string
  status: RiskStatus
  level: RiskLevel
  claim: string
}

export interface RiskCardPayload {
  topRisk: RiskKey
  risks: RiskCardItem[]
  mock?: boolean
}

export interface OutcomeCardPayload {
  predOutcome: OutcomeLabel
  probWin: number
  confidence: 'high' | 'medium' | 'low'
  drivers: string[]
  mock?: boolean
  /** rule / hybrid_llm / rule_fallback 等，用于展示是否真走了 Agent B 大模型 */
  source?: string
  apiAttempts?: number
}

export interface NotificationCardPayload {
  action: 'created_opportunity' | 'appended_visit'
  caseId: string
  displayName: string
  visitNo?: number
  seq?: number
  detailUrl: string
  mock?: boolean
}

export interface ErrorCardPayload {
  code: string
  message: string
}

export type PlanStatus = 'planned' | 'done' | 'cancelled'

export interface PlanRecord {
  id: string
  caseId: string
  displayName?: string
  customer?: string
  planDate: string
  purpose: string
  status: PlanStatus
  createdAt: string
  updatedAt: string
}
