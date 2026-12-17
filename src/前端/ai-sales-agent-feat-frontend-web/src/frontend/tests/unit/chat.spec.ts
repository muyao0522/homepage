import { describe, expect, it } from 'vitest'
import { buildMockDraft, buildMockFeature, deriveTitle } from '@/features/chat/chatMock'

describe('chat mock helpers', () => {
  it('derives a short title from the first message', () => {
    expect(deriveTitle('新建商机，某精密制造 MCP 平台')).toContain('某精密制造')
    expect(deriveTitle('   ')).toBe('新对话')
  })

  it('detects a new visit when the session is bound to a case', () => {
    const draft = buildMockDraft('给这个商机追加一次拜访，客户说预算批了', true, '方案探讨')
    expect(draft.intent).toBe('new_visit')
    expect(draft.stageBefore).toBe('方案探讨')
    expect(draft.changes[0].evidence).toBe('给这个商机追加一次拜访，客户说预算批了')
  })

  it('flags missing details for vague input', () => {
    const draft = buildMockDraft('聊得不错', false)
    expect(draft.missing.length).toBeGreaterThan(0)
  })

  it('builds a feature with verbatim evidence and cadence', () => {
    const draft = buildMockDraft('新建商机：客户A，预算要推迟到下一季度', false)
    const feature = buildMockFeature('custom_chat_test', 1, 1, draft, '需求确认')
    expect(feature.seq).toBe(1)
    expect(feature.after_visit).toBe(1)
    expect(feature.changes[0].evidence).toBe('新建商机：客户A，预算要推迟到下一季度')
    expect(feature.cadence.changes_count).toBe(1)
  })
})
