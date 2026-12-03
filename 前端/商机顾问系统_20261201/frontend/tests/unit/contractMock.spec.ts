import { describe, expect, it } from 'vitest'
import type { AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { contractMockAdapter } from '@/api/contractMock'
import type { RiskSnapshot } from '@/types/domain'

function call(method: string, url: string, data?: unknown, params?: Record<string, unknown>) {
  const config = {
    method,
    url,
    data: data === undefined ? undefined : JSON.stringify(data),
    params,
    headers: {},
  } as unknown as InternalAxiosRequestConfig
  return contractMockAdapter(config) as Promise<AxiosResponse>
}

describe('契约替身', () => {
  it('返回 Agent A 案例与帧', async () => {
    const cases = await call('get', '/api/cases')
    expect(cases.data.cases).toHaveLength(8)

    const frames = await call('get', '/api/cases/case_01/frames')
    expect(frames.data.frames.length).toBeGreaterThan(0)
    const change = frames.data.frames.find((item: { changes: unknown[] }) => item.changes.length)
      ?.changes[0]
    expect(change).toHaveProperty('new_text')
    expect(change).toHaveProperty('new_type')
  })

  it('返回五类风险快照与 Agent B 结果', async () => {
    const snapshotRes = await call('get', '/api/cases/case_01/snapshots', undefined, { seq: 20 })
    const snapshot = snapshotRes.data as RiskSnapshot
    expect(Object.keys(snapshot.risks)).toHaveLength(5)

    const generated = await call('post', '/api/agent-b/generate', {
      snapshot,
      options: { use_llm: false, outcome_mode: 'rule' },
    })
    expect(generated.data.ok).toBe(true)
    expect(generated.data.data.contract_version).toBe('agent_b_result_v1')
    expect(generated.data.data.strategy.strategies).toHaveLength(2)
  })

  it('what-if 按预设改变风险并返回结局对比', async () => {
    const snapshotRes = await call('get', '/api/cases/case_01/snapshots', undefined, { seq: 20 })
    const snapshot = snapshotRes.data as RiskSnapshot

    const result = await call('post', '/api/agent-b/what-if', {
      snapshot,
      patch: 'budget_approved',
      include_outcome: true,
      options: { outcome_mode: 'rule' },
    })

    expect(result.data.ok).toBe(true)
    expect(result.data.data.after.risks.budget.status).toBe('absent')
    expect(result.data.data.outcomes.before.pred_outcome).toBeTruthy()
    expect(result.data.data.response.strategy).toBeTruthy()
  })
})
