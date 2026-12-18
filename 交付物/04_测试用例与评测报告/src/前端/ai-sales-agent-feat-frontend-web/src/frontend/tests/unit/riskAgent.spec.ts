import { describe, expect, it } from 'vitest'
import { adaptFrames, mapCaseSummary } from '@/api/riskAgent'
import type { RiskAgentFrame } from '@/api/schemas'

describe('riskAgent 适配层', () => {
  it('把后端案例摘要映射为 CaseSummary', () => {
    const summary = mapCaseSummary({
      case_id: 'case_01',
      frames: 75,
      date_start: '2026-06-05',
      date_end: '2026-10-29',
      stages: ['需求确认', '方案探讨', '价值验证', '商务合同'],
    })

    expect(summary.caseId).toBe('case_01')
    expect(summary.seqCount).toBe(75)
    expect(summary.firstDate).toBe('2026-06-05')
    expect(summary.lastDate).toBe('2026-10-29')
    expect(summary.latestStage).toBe('商务合同')
    expect(summary.split).toBe('train')
  })

  it('补齐 stage_before 并按日期重算 cadence', () => {
    const frames: RiskAgentFrame[] = [
      {
        seq: 1,
        after_visit: 1,
        date: '2026-06-01',
        stage_after: '需求确认',
        changes: [],
      },
      {
        seq: 2,
        after_visit: 2,
        date: '2026-06-10',
        stage_after: '方案探讨',
        changes: [
          {
            field: 'budget.status',
            label: '预算状态',
            new: '预算待批',
            new_type: 'str',
            quote: '客户说预算还在审批。',
          },
        ],
      },
    ]

    const records = adaptFrames('case_01', frames)

    expect(records).toHaveLength(2)
    expect(records[0].stage_before).toBe('需求确认')
    expect(records[0].stage_changed).toBe(false)
    expect(records[1].stage_before).toBe('需求确认')
    expect(records[1].stage_changed).toBe(true)
    expect(records[1].cadence.days_since_first).toBe(9)
    expect(records[1].cadence.days_since_last_change).toBe(0)
    expect(records[1].changes[0].evidence).toBe('客户说预算还在审批。')
  })

  it('按 new_type 还原数组与键值组', () => {
    const frames: RiskAgentFrame[] = [
      {
        seq: 1,
        after_visit: 1,
        date: '2026-06-01',
        stage_after: '需求确认',
        changes: [
          {
            field: 'competition.options',
            label: '竞品方案',
            new_type: 'list',
            new_text: '离线回测、三场景试运行',
            quote: '客户提到了离线回测和三场景试运行。',
          },
          {
            field: 'stakeholders',
            label: '关键人',
            new_type: 'dict',
            new_text: '叶知秋：调岗；新负责人：观望',
            quote: '叶知秋调岗了，新负责人还在观望。',
          },
        ],
      },
    ]

    const [record] = adaptFrames('case_01', frames)

    expect(record.changes[0].new).toEqual(['离线回测', '三场景试运行'])
    expect(record.changes[1].new).toEqual({ 叶知秋: '调岗', 新负责人: '观望' })
  })
})
