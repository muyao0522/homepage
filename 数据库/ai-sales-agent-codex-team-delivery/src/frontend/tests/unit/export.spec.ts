import { describe, expect, it } from 'vitest'
import type { AnalysisBundle, RiskEntry, RiskKey, RiskSnapshot } from '@/types/domain'
import { RISK_KEYS } from '@/types/domain'
import {
  buildOutcomeCsv,
  buildReportMarkdown,
  buildRiskJsonl,
  validateBundle,
} from '@/utils/export'

function absentEntry(): RiskEntry {
  return {
    status: 'absent',
    level: 'low',
    claim: '当前未发现风险信号',
    evidence: [],
    gaps: [],
  }
}

function snapshot(): RiskSnapshot {
  const risks = Object.fromEntries(RISK_KEYS.map((key) => [key, absentEntry()])) as Record<
    RiskKey,
    RiskEntry
  >
  risks.budget = {
    status: 'present',
    level: 'high',
    claim: '预算审批受阻',
    evidence: [{ seq: 1, field: 'budget.status', quote: '预算还在审批中。' }],
    gaps: ['预算额度'],
  }
  return {
    case_id: 'case_x',
    seq: 1,
    context: { stage: '需求确认' },
    risks,
  }
}

const bundle: AnalysisBundle = {
  caseId: 'case_x',
  risks: [snapshot()],
  outcomes: [
    {
      case_id: 'case_x',
      seq: 1,
      pred_outcome: '延期',
      prob_win: 0.42,
    },
  ],
  meta: {
    modelName: 'mock',
    modelVersion: '1.0',
    promptVersion: 'p1',
    generatedAt: '2026-01-01T00:00:00.000Z',
    mode: 'rule',
  },
}

describe('export builders', () => {
  it('风险 JSONL 每行包含五类风险', () => {
    const lines = buildRiskJsonl(bundle).trim().split('\n')
    expect(lines).toHaveLength(1)
    const parsed = JSON.parse(lines[0]!)
    expect(Object.keys(parsed.risks).sort()).toEqual([...RISK_KEYS].sort())
  })

  it('结局 CSV 表头与字段正确', () => {
    const csv = buildOutcomeCsv(bundle)
    expect(csv.split('\n')[0]).toBe('case_id,seq,pred_outcome,prob_win')
    expect(csv).toContain('case_x,1,延期,0.42')
  })

  it('合法 bundle 通过校验', () => {
    expect(validateBundle(bundle)).toEqual([])
  })

  it('报告包含标题与风险段落', () => {
    const report = buildReportMarkdown(bundle, bundle.risks[0]!)
    expect(report).toContain('# 商机风险分析报告 · case_x')
    expect(report).toContain('### 预算')
    expect(report).toContain('最终提交以 run_pipeline.py 产物为准')
  })
})
