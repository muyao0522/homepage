import { describe, expect, it } from 'vitest'
import { formatSeqVisit } from '@/utils/format'

describe('formatSeqVisit', () => {
  it('seq 与 after_visit 不等时双标注', () => {
    expect(formatSeqVisit(42, 40)).toBe('第 42 条记录 · 第 40 次拜访')
  })

  it('seq 与 after_visit 相等时只显示记录序号', () => {
    expect(formatSeqVisit(12, 12)).toBe('第 12 条记录')
  })

  it('缺少 after_visit 或 seq 时安全降级', () => {
    expect(formatSeqVisit(12)).toBe('第 12 条记录')
    expect(formatSeqVisit(0, 0)).toBe('—')
    expect(formatSeqVisit()).toBe('—')
  })
})
