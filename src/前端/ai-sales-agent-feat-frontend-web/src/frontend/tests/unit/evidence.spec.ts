import { describe, expect, it } from 'vitest'
import type { FeatureRecord } from '@/types/domain'
import { resolveEvidenceIntegrity } from '@/utils/evidence'

const features: FeatureRecord[] = [
  {
    case_id: 'case_x',
    seq: 1,
    after_visit: 1,
    date: '2026-01-01',
    stage_before: '需求确认',
    stage_after: '需求确认',
    stage_changed: false,
    changes: [
      {
        field: 'budget.status',
        label: '预算状态',
        old: null,
        new: '预算待批',
        evidence: '预算还在审批中，额度尚未确定。',
      },
    ],
    new_facts: ['预算待批'],
    cadence: { days_since_last_change: 0, days_since_first: 0, changes_count: 1 },
  },
  {
    case_id: 'case_x',
    seq: 2,
    after_visit: 2,
    date: '2026-01-08',
    stage_before: '需求确认',
    stage_after: '方案探讨',
    stage_changed: true,
    changes: [
      {
        field: 'budget.status',
        label: '预算状态',
        old: '预算待批',
        new: '推迟到下一季度',
        evidence: '预算审批推迟到下一季度。',
      },
    ],
    new_facts: ['预算推迟'],
    cadence: { days_since_last_change: 7, days_since_first: 7, changes_count: 1 },
  },
]

describe('resolveEvidenceIntegrity', () => {
  it('在当前前缀内找得到原文时返回 ok', () => {
    const result = resolveEvidenceIntegrity(features, 1, {
      seq: 1,
      field: 'budget.status',
      quote: '预算还在审批中',
    })
    expect(result).toBe('ok')
  })

  it('引用晚于当前截止时返回 future', () => {
    const result = resolveEvidenceIntegrity(features, 1, {
      seq: 2,
      field: 'budget.status',
      quote: '预算审批推迟到下一季度',
    })
    expect(result).toBe('future')
  })

  it('前缀内找不到原文时返回 not_found', () => {
    const result = resolveEvidenceIntegrity(features, 2, {
      seq: 1,
      field: 'budget.status',
      quote: '这段原文不存在',
    })
    expect(result).toBe('not_found')
  })
})
