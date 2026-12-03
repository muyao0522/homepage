import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { agentB, agentBClient } from '@/api/agentB'
import { agentBResultSchema } from '@/api/agentBSchemas'
import type { RiskSnapshot } from '@/types/domain'

function readFixture(name: string): unknown {
  return JSON.parse(
    readFileSync(resolve(process.cwd(), 'tests/fixtures/agentB', name), 'utf8'),
  ) as unknown
}

const resultSample = readFixture('agent_b_result_sample.json')
const requestSample = readFixture('agent_b_request_sample.json') as unknown as RiskSnapshot

afterEach(() => {
  vi.restoreAllMocks()
})

describe('Agent B schema', () => {
  it('能解析官方响应样例', () => {
    const result = agentBResultSchema.parse(resultSample)

    expect(result.contract_version).toBe('agent_b_result_v1')
    expect(result.outcome?.pred_outcome).toBe('延期')
    expect(result.outcome?.confidence).toBe('high')
    expect(result.strategy?.mode).toBe('risk_mitigation')
    expect(result.strategy?.main_risk.category).toBe('budget')
    expect(result.strategy?.strategies).toHaveLength(2)
    expect(result.validation.outcome_ok).toBe(true)
    expect(result.validation.strategy_ok).toBe(true)
  })

  it('拒绝缺少主风险的策略结构', () => {
    const broken = JSON.parse(JSON.stringify(resultSample)) as Record<string, unknown>
    const data = broken as { strategy: Record<string, unknown> }
    delete data.strategy.main_risk

    expect(() => agentBResultSchema.parse(broken)).toThrow()
  })
})

describe('agentB client', () => {
  it('generate 会按契约包一层 snapshot + options', async () => {
    const post = vi
      .spyOn(agentBClient, 'post')
      .mockResolvedValue({ data: { ok: true, data: resultSample } } as never)

    const result = await agentB.generate(requestSample, { use_llm: false, outcome_mode: 'rule' })

    expect(result.case_id).toBe('case_demo')
    expect(post).toHaveBeenCalledWith('/api/agent-b/generate', {
      snapshot: requestSample,
      options: { use_llm: false, outcome_mode: 'rule' },
    })
  })

  it('what-if 会透传 patch 与 include_outcome', async () => {
    const whatIfData = {
      preset: 'budget_approved',
      before: {},
      after: {},
      diff: {},
      response: {},
    }
    const post = vi
      .spyOn(agentBClient, 'post')
      .mockResolvedValue({ data: { ok: true, data: whatIfData } } as never)

    const result = await agentB.whatIf(requestSample, 'budget_approved', false)

    expect(result.preset).toBe('budget_approved')
    expect(post).toHaveBeenCalledWith('/api/agent-b/what-if', {
      snapshot: requestSample,
      patch: 'budget_approved',
      include_outcome: false,
      options: { outcome_mode: 'rule' },
    })
  })

  it('health 解析平铺响应', async () => {
    vi.spyOn(agentBClient, 'get').mockResolvedValue({
      data: { ok: true, service: 'agent-b', contract_version: 'agent_b_result_v1' },
    } as never)

    const result = await agentB.health()

    expect(result.service).toBe('agent-b')
    expect(result.contract_version).toBe('agent_b_result_v1')
  })

  it('ok=false 时抛出 ApiError', async () => {
    vi.spyOn(agentBClient, 'post').mockResolvedValue({
      data: { ok: false, error: { code: 'INVALID_SNAPSHOT', message: '快照不合法' } },
    } as never)

    await expect(agentB.generate(requestSample)).rejects.toThrow('快照不合法')
  })
})
