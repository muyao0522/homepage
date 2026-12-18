import { describe, expect, it } from 'vitest'
import { analysisService, caseService } from '@/api/services'

describe('mock API services', () => {
  it('返回 8 组案例', async () => {
    const cases = await caseService.list()
    expect(cases).toHaveLength(8)
    expect(cases.every((item) => Boolean(item.displayName))).toBe(true)
  })

  it('加载 features 并生成同长度的风险与结局', async () => {
    const features = await caseService.features('case_01')
    expect(features.length).toBeGreaterThan(0)
    expect(features[0]?.seq).toBe(1)

    const bundle = await analysisService.run('case_01', features)
    expect(bundle.risks).toHaveLength(features.length)
    expect(bundle.outcomes).toHaveLength(features.length)
    expect(Object.keys(bundle.risks[0]!.risks)).toHaveLength(5)
  })
})
