import { z } from 'zod'
import type {
  EvidenceItem,
  FeatureRecord,
  OutcomePrediction,
  RiskEntry,
  RiskKey,
  RiskSnapshot,
} from '@/types/domain'
import { MODEL_PROVIDER_IDS, RISK_KEYS } from '@/types/domain'

export const changeValueSchema = z.union([
  z.string(),
  z.array(z.string()),
  z.record(z.string(), z.string()),
  z.null(),
])

export const changeEventSchema = z.object({
  field: z.string(),
  label: z.string(),
  old: changeValueSchema,
  new: changeValueSchema,
  evidence: z.string(),
})

export const cadenceSchema = z.object({
  days_since_last_change: z.number(),
  days_since_first: z.number(),
  changes_count: z.number(),
})

export const featureRecordSchema = z.object({
  case_id: z.string().min(1),
  seq: z.number().int().min(1),
  after_visit: z.number().int().min(1),
  date: z.string().min(1),
  stage_before: z.string(),
  stage_after: z.string(),
  stage_changed: z.boolean(),
  changes: z.array(changeEventSchema),
  new_facts: z.array(z.string()),
  cadence: cadenceSchema,
})

export const evidenceItemSchema = z.object({
  seq: z.number().int().min(1),
  field: z.string().optional(),
  quote: z.string(),
})

export const riskEntrySchema = z.object({
  status: z.enum(['present', 'uncertain', 'absent']),
  level: z.enum(['low', 'medium', 'high', 'critical']),
  claim: z.string(),
  evidence: z.array(evidenceItemSchema),
  gaps: z.array(z.string()),
  confidence: z.number().optional(),
})

export const riskSnapshotSchema = z.object({
  case_id: z.string().min(1),
  seq: z.number().int().min(1),
  context: z.object({
    stage: z.string(),
    cadence: cadenceSchema.optional(),
  }),
  risks: z.object({
    budget: riskEntrySchema,
    decision_chain: riskEntrySchema,
    competition: riskEntrySchema,
    timeline: riskEntrySchema,
    relationship: riskEntrySchema,
  }),
  summary: z.record(z.string(), z.unknown()).optional(),
})

export const outcomePredictionSchema = z.object({
  case_id: z.string().min(1),
  seq: z.number().int().min(1),
  pred_outcome: z.enum(['赢单', '丢单', '停滞', '暂停', '延期']),
  prob_win: z.number().min(0).max(1).optional(),
})

export const evalSummarySchema = z
  .object({
    datasetVersion: z.string(),
    model: z.object({
      provider: z.enum(MODEL_PROVIDER_IDS).optional(),
      providerName: z.string().optional(),
      name: z.string(),
      version: z.string(),
      promptVersion: z.string(),
      temperature: z.number().optional(),
    }),
    riskOnly: z.object({
      perClass: z.array(
        z.object({
          key: z.enum(RISK_KEYS as [RiskKey, ...RiskKey[]]),
          precision: z.number(),
          recall: z.number(),
          f1: z.number(),
          tp: z.number(),
          fp: z.number(),
          fn: z.number(),
        }),
      ),
      macroF1: z.number().optional(),
    }),
    outcomeOnlyGoldRisk: z.object({
      n: z.number(),
      accuracy: z.number(),
      macroF1: z.number(),
    }),
    endToEnd: z.object({
      n: z.number(),
      accuracy: z.number(),
      macroF1: z.number(),
    }),
  })
  .passthrough()

export const caseSummarySchema = z
  .object({
    caseId: z.string().min(1),
    split: z.enum(['train', 'test', 'custom']),
    seqCount: z.number().int().min(0),
    firstDate: z.string(),
    lastDate: z.string(),
    latestStage: z.string(),
    hasLabels: z.boolean(),
    displayName: z.string().optional(),
    customer: z.string().optional(),
    demoMeta: z.boolean().optional(),
    isCustom: z.boolean().optional(),
  })
  .passthrough()

export const analysisMetaSchema = z.object({
  modelName: z.string(),
  modelVersion: z.string(),
  promptVersion: z.string(),
  generatedAt: z.string(),
  mode: z.enum(['rule', 'llm', 'hybrid']),
  elapsedMs: z.number().optional(),
})

export const analysisBundleSchema = z.object({
  caseId: z.string().min(1),
  risks: z.array(riskSnapshotSchema),
  outcomes: z.array(outcomePredictionSchema),
  meta: analysisMetaSchema,
})

export const strategyActionSchema = z.object({
  owner: z.string(),
  dueInDays: z.number(),
  target: z.string(),
  action: z.string(),
  result: z.string(),
})

export const strategySchema = z.object({
  id: z.enum(['A', 'B']),
  targetRisk: z.enum(RISK_KEYS as [RiskKey, ...RiskKey[]]),
  title: z.string(),
  summary: z.string(),
  actions: z.array(strategyActionSchema),
  conditions: z.array(z.string()),
  benefits: z.array(z.string()),
  costs: z.array(z.string()),
  newRisks: z.array(z.string()),
  validationSignals: z.array(z.string()),
  stopConditions: z.array(z.string()),
})

export const strategyBundleSchema = z.object({
  caseId: z.string(),
  seq: z.number().int().min(1),
  mainRisk: z.enum(RISK_KEYS as [RiskKey, ...RiskKey[]]),
  strategies: z.array(strategySchema).length(2),
  recommended: z.enum(['A', 'B']).optional(),
  pending: z.array(z.string()),
})

export const riskStateSchema = z.object({
  status: z.enum(['present', 'uncertain', 'absent']),
  level: z.enum(['low', 'medium', 'high', 'critical']),
  claim: z.string(),
})

export const scenarioPatchSchema = z.object({
  budgetStatus: z.enum(['approved', 'pending', 'unknown', 'rejected']).optional(),
  decisionAttitude: z.enum(['supportive', 'neutral', 'opposed', 'unknown']).optional(),
  competitorProgress: z.enum(['none', 'contacted', 'piloting', 'shortlisted']).optional(),
  deadline: z.string().optional(),
  keyPersonChange: z.boolean().optional(),
})

export const scenarioResultSchema = z.object({
  baseline: riskSnapshotSchema,
  variant: riskSnapshotSchema,
  diff: z.object({
    changed: z.array(
      z.object({
        key: z.enum(RISK_KEYS as [RiskKey, ...RiskKey[]]),
        before: riskStateSchema,
        after: riskStateSchema,
        reason: z.string(),
      }),
    ),
    unchanged: z.array(
      z.object({
        key: z.enum(RISK_KEYS as [RiskKey, ...RiskKey[]]),
        state: riskStateSchema,
      }),
    ),
    outcomeBefore: z.enum(['赢单', '丢单', '停滞', '暂停', '延期']).optional(),
    outcomeAfter: z.enum(['赢单', '丢单', '停滞', '暂停', '延期']).optional(),
    strategyChanged: z.boolean(),
    strategyNote: z.string().optional(),
    summary: z.string(),
  }),
  patch: scenarioPatchSchema,
  strategiesAfter: strategyBundleSchema.optional(),
})

export const modelProviderSchema = z.object({
  id: z.enum(MODEL_PROVIDER_IDS),
  name: z.string(),
  description: z.string(),
  baseUrl: z.string(),
  compatible: z.enum(['openai', 'custom']),
  models: z.array(z.string()),
  requiresKey: z.boolean(),
  docsUrl: z.string().optional(),
})

export const modelConfigSchema = z.object({
  provider: z.enum(MODEL_PROVIDER_IDS),
  model: z.string().min(1),
  baseUrl: z.string().optional(),
  temperature: z.number().min(0).max(2).optional(),
  maxTokens: z.number().int().min(1).optional(),
  useServerKey: z.boolean(),
  hasKey: z.boolean().optional(),
  keyMasked: z.string().optional(),
})

export const modelTestResultSchema = z.object({
  ok: z.boolean(),
  code: z.string().optional(),
  message: z.string(),
  model: z.string(),
  latencyMs: z.number(),
})

const rawChangeValueSchema = z.union([
  z.string(),
  z.array(z.string()),
  z.record(z.string(), z.string()),
  z.null(),
])

export const riskAgentCaseSchema = z
  .object({
    case_id: z.string().min(1),
    frames: z.number().int().min(0),
    date_start: z.string(),
    date_end: z.string(),
    stages: z.array(z.string()).optional(),
    latest_seq: z.number().int().min(0).optional(),
    risk_summary: z.record(z.string(), z.string()).optional(),
  })
  .passthrough()

export const riskAgentCasesSchema = z
  .object({
    api_version: z.string().optional(),
    cases: z.array(riskAgentCaseSchema),
  })
  .passthrough()

export const riskAgentFrameChangeSchema = z
  .object({
    idx: z.number().int().optional(),
    field: z.string(),
    group: z.string().optional(),
    subfield: z.string().optional(),
    label: z.string(),
    old: rawChangeValueSchema.optional(),
    old_text: z.string().optional(),
    new: rawChangeValueSchema.optional(),
    new_text: z.string().optional(),
    new_type: z.string().optional(),
    quote: z.string().optional(),
    evidence: z.string().optional(),
  })
  .passthrough()

export const riskAgentFrameSchema = z
  .object({
    case_id: z.string().optional(),
    seq: z.number().int().min(1),
    after_visit: z.number().int().min(1).optional(),
    date: z.string(),
    stage_before: z.string().optional(),
    stage_after: z.string(),
    no_change: z.boolean().optional(),
    changes: z.array(riskAgentFrameChangeSchema),
    new_facts: z.array(z.string()).optional(),
  })
  .passthrough()

export const riskAgentFramesSchema = z
  .object({
    api_version: z.string().optional(),
    frames: z.array(riskAgentFrameSchema),
  })
  .passthrough()

export const riskAgentHealthSchema = z
  .object({
    api_version: z.string().optional(),
    status: z.string(),
    rule_version: z.string().optional(),
    frozen_consistent: z.boolean().optional(),
    cases_loaded: z.number().int().optional(),
  })
  .passthrough()

export const riskAgentRiskTimelineSchema = z
  .object({
    api_version: z.string().optional(),
    case_id: z.string(),
    risk_type: z.enum(RISK_KEYS as [RiskKey, ...RiskKey[]]),
    onset_seq: z.number().int().nullable().optional(),
    current_status: z.enum(['present', 'uncertain', 'absent']),
    timeline: z.array(
      z.object({
        seq: z.number().int().min(1),
        status: z.enum(['present', 'uncertain', 'absent']),
        level: z.enum(['low', 'medium', 'high', 'critical']),
      }),
    ),
  })
  .passthrough()

export const riskAgentEvidenceSchema = z
  .object({
    api_version: z.string().optional(),
    case_id: z.string(),
    upto_seq: z.number().int().optional(),
    count: z.number().int().min(0),
    items: z.array(evidenceItemSchema),
  })
  .passthrough()

export type RiskAgentCase = z.infer<typeof riskAgentCaseSchema>
export type RiskAgentFrameChange = z.infer<typeof riskAgentFrameChangeSchema>
export type RiskAgentFrame = z.infer<typeof riskAgentFrameSchema>
export type RiskAgentHealth = z.infer<typeof riskAgentHealthSchema>
export type RiskAgentRiskTimeline = z.infer<typeof riskAgentRiskTimelineSchema>
export type RiskAgentEvidence = z.infer<typeof riskAgentEvidenceSchema>

export function parseFeatureLines(raw: string): FeatureRecord[] {
  return raw
    .split(/\r?\n/)
    .filter((line) => line.trim().length > 0)
    .map((line, index) => {
      const parsed = featureRecordSchema.safeParse(JSON.parse(line))
      if (!parsed.success) {
        throw new Error(`features 第 ${index + 1} 行校验失败：${parsed.error.message}`)
      }
      return parsed.data as FeatureRecord
    })
}

export function validateSnapshot(snapshot: RiskSnapshot): string[] {
  const errors: string[] = []
  const parsed = riskSnapshotSchema.safeParse(snapshot)
  if (!parsed.success) {
    errors.push(
      parsed.error.issues.map((issue) => issue.path.join('.') + ' ' + issue.message).join('；'),
    )
    return errors
  }
  for (const key of RISK_KEYS) {
    const entry: RiskEntry = snapshot.risks[key]
    if (entry.status === 'present' && entry.evidence.length === 0) {
      errors.push(`${key} 为 present 但没有证据`)
    }
    if (entry.confidence !== undefined && (entry.confidence < 0 || entry.confidence > 1)) {
      errors.push(`${key} confidence 超出 0-1`)
    }
    for (const ev of entry.evidence) {
      const item: EvidenceItem = ev
      if (item.seq > snapshot.seq) {
        errors.push(`${key} 证据 seq=${item.seq} 超出快照 seq=${snapshot.seq}`)
      }
    }
  }
  return errors
}

export function validateOutcome(outcome: OutcomePrediction): string[] {
  const parsed = outcomePredictionSchema.safeParse(outcome)
  return parsed.success ? [] : [parsed.error.issues.map((issue) => issue.message).join('；')]
}
