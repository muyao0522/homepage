import { describe, expect, it } from 'vitest'
import type { RiskEntry, RiskKey, RiskSnapshot } from '@/types/domain'
import { RISK_KEYS } from '@/types/domain'
import { buildStrategies, predictOutcome } from '@/mocks/analyzer'

function entry(status: RiskEntry['status'], level: RiskEntry['level']): RiskEntry {
  return {
    status,
    level,
    claim: '测试结论',
    evidence: status === 'present' ? [{ seq: 1, quote: '测试证据' }] : [],
    gaps: [],
  }
}

function makeSnapshot(overrides: Partial<Record<RiskKey, RiskEntry>>): RiskSnapshot {
  const base = Object.fromEntries(RISK_KEYS.map((key) => [key, entry('absent', 'low')])) as Record<
    RiskKey,
    RiskEntry
  >
  return {
    case_id: 'case_x',
    seq: 1,
    context: { stage: '需求确认' },
    risks: { ...base, ...overrides },
  }
}

describe('mock analyzer', () => {
  it('无风险时倾向于赢单', () => {
    const outcome = predictOutcome(makeSnapshot({}))
    expect(outcome.pred_outcome).toBe('赢单')
    expect(outcome.prob_win).toBeGreaterThan(0.8)
  })

  it('高风险会降低赢单概率', () => {
    const outcome = predictOutcome(
      makeSnapshot({
        budget: entry('present', 'critical'),
        decision_chain: entry('present', 'critical'),
      }),
    )
    expect(outcome.prob_win).toBeLessThan(0.6)
    expect(['丢单', '暂停', '停滞', '延期']).toContain(outcome.pred_outcome)
  })

  it('策略包含 A/B 两条并给出推荐', () => {
    const bundle = buildStrategies(makeSnapshot({ budget: entry('present', 'high') }))
    expect(bundle.mainRisk).toBe('budget')
    expect(bundle.strategies.map((item) => item.id)).toEqual(['A', 'B'])
    expect(bundle.recommended).toBe('A')
  })
})
