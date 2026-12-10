import { z } from 'zod'

const outcomeLabelSchema = z.enum(['赢单', '丢单', '停滞', '暂停', '延期'])
const riskCategorySchema = z.enum([
  'budget',
  'decision_chain',
  'competition',
  'timeline',
  'relationship',
])
const riskStatusSchema = z.enum(['present', 'uncertain', 'absent'])
const riskLevelSchema = z.enum(['low', 'medium', 'high', 'critical'])
const strategyIdSchema = z.enum(['A', 'B'])

const priorityBandSchema = z.enum([
  'present_critical',
  'present_high',
  'uncertain_critical',
  'present_medium',
  'uncertain_high',
  'uncertain_medium',
  'present_low',
  'uncertain_low',
  'absent',
])

const priorityRuleSchema = z.enum([
  'budget_gate',
  'early_competition',
  'key_relationship',
  'decision_chain',
  'competition',
  'timeline',
  'relationship',
  'fallback',
  'info_budget',
  'info_decision_chain',
  'info_fallback',
  'all_absent',
])

/** Agent B 结局预测；字段比前端旧的 OutcomePrediction 更丰富。 */
export const agentBOutcomeSchema = z
  .object({
    case_id: z.string().min(1),
    seq: z.number().int().min(1),
    pred_outcome: outcomeLabelSchema,
    prob_win: z.number().min(0).max(1).optional(),
    confidence: z.string().optional(),
    drivers: z.array(z.string()).optional(),
    score_breakdown: z.record(z.string(), z.number()).optional(),
    top2_candidates: z.array(z.string()).optional(),
    score_margin: z.number().optional(),
    source: z.string().optional(),
    api_failed: z.boolean().optional(),
    api_attempts: z.number().int().min(0).optional(),
    evidence_source: z.string().optional(),
    failure_reason: z.string().optional(),
  })
  .passthrough()

const evidenceRefSchema = z
  .object({
    seq: z.number().int().min(1),
    quote: z.string().min(1),
  })
  .passthrough()

const runnerUpSchema = z
  .object({
    category: riskCategorySchema,
    status: riskStatusSchema,
    level: riskLevelSchema,
    priority_band: priorityBandSchema,
    priority_rule: priorityRuleSchema,
  })
  .passthrough()

const mainRiskSchema = z
  .object({
    category: riskCategorySchema,
    status: riskStatusSchema,
    level: riskLevelSchema,
    reason: z.string().min(1),
    evidence_refs: z.array(evidenceRefSchema),
    why_main: z.string().min(1),
    runner_up: runnerUpSchema.nullable(),
    why_not_runner_up: z.string().min(1),
    priority_band: priorityBandSchema,
    priority_rule: priorityRuleSchema,
    tie: z.boolean(),
  })
  .passthrough()

const secondaryRiskSchema = z
  .object({
    category: riskCategorySchema,
    status: riskStatusSchema,
    level: riskLevelSchema,
    action: z.enum(['并行', '监控', '暂缓', '待确认', '不适用']),
  })
  .passthrough()

const basisSchema = z.union([
  z
    .object({
      type: z.literal('evidence'),
      seq: z.number().int().min(1),
      quote: z.string().min(1),
    })
    .passthrough(),
  z
    .object({
      type: z.literal('gap'),
      gap: z.string().min(1),
    })
    .passthrough(),
])

const actionSchema = z
  .object({
    when: z.string().min(1),
    who: z.string().min(1),
    what: z.string().min(1),
    output: z.string().min(1),
    why: z.string().min(1),
    basis: basisSchema,
  })
  .passthrough()

const costBreakdownSchema = z
  .object({
    time: z.string().min(1),
    resource: z.string().min(1),
    relationship: z.string().min(1),
    opportunity_cost: z.string().min(1),
  })
  .passthrough()

const strategySchema = z
  .object({
    id: strategyIdSchema,
    name: z.string().min(1),
    archetype: z.string().min(1),
    target_risk: riskCategorySchema,
    actions: z.array(actionSchema).min(2).max(4),
    sequence_rationale: z.string().min(1),
    prerequisites: z.array(z.string().min(1)).min(1),
    benefits: z.array(z.string().min(1)).min(1),
    benefit_metrics: z.array(z.string().min(1)).min(1),
    costs: z.array(z.string().min(1)).min(1),
    cost_breakdown: costBreakdownSchema,
    new_risks: z.array(z.string().min(1)).min(1),
    verification: z.string().min(1),
    stop_condition: z.string().min(1),
    suitability: z.string().min(1),
  })
  .passthrough()

const matrixRowSchema = z
  .object({
    dimension: z.string().min(1),
    A: z.string().min(1),
    B: z.string().min(1),
  })
  .passthrough()

const comparisonSchema = z
  .object({
    dimensions: z.array(z.string().min(1)).min(1),
    matrix: z.array(matrixRowSchema).min(6),
    recommendation: strategyIdSchema,
    why_not_other: z.string().min(1),
    recommendation_reason: z.string().min(1),
    switch_conditions: z.array(z.string().min(1)).min(1),
  })
  .passthrough()

const followUpSchema = z
  .object({
    when: z.string().min(1),
    what: z.string().min(1),
    output: z.string().min(1),
  })
  .passthrough()

const nextVisitSchema = z
  .object({
    strategy_id: strategyIdSchema,
    goal: z.string().min(1),
    agenda: z.array(z.string().min(1)).min(1),
    questions: z.array(z.string().min(1)).min(1),
    desired_outputs: z.array(z.string().min(1)).min(1),
    follow_ups: z.array(followUpSchema),
    owner: z.string().min(1),
    timing: z.string().min(1),
    success_signal: z.string().min(1),
  })
  .passthrough()

const factBoundarySchema = z
  .object({
    known: z.array(z.string().min(1)).min(1),
    assumptions: z.array(z.string().min(1)),
    not_claimed: z.array(z.string().min(1)).min(1),
  })
  .passthrough()

/** 策略 v2：Agent B 直接给出主风险、次风险、A/B、对比与下一次拜访。 */
export const agentBStrategyBundleSchema = z
  .object({
    contract_version: z.literal('strategy_bundle_v2'),
    case_id: z.string().min(1),
    seq: z.number().int().min(1),
    mode: z.enum(['risk_mitigation', 'information_insufficient']),
    main_risk: mainRiskSchema,
    secondary_risks: z.array(secondaryRiskSchema),
    strategies: z.array(strategySchema).length(2),
    comparison: comparisonSchema,
    next_visit: nextVisitSchema,
    pending_questions: z.array(z.string().min(1)),
    fact_boundary: factBoundarySchema,
  })
  .passthrough()

const validationSchema = z
  .object({
    outcome_ok: z.boolean(),
    strategy_ok: z.boolean(),
    outcome_error: z.string().nullable(),
    strategy_error: z.string().nullable(),
    strategy_warnings: z.array(z.string()),
  })
  .passthrough()

const metaSchema = z
  .object({
    outcome_source: z.string().nullable(),
    outcome_mode: z.string().nullable(),
    strategy_contract_version: z.string().nullable(),
    strategy_llm: z.record(z.string(), z.unknown()),
  })
  .passthrough()

// Agent B 回传的 snapshot 允许比 Agent A 的 FeatureRecord 更宽松（例如 cadence 缺 changes_count）。
const snapshotLooseSchema = z
  .object({
    case_id: z.string().min(1),
    seq: z.number().int().min(1),
    context: z.record(z.string(), z.unknown()),
    risks: z.record(z.string(), z.unknown()),
  })
  .passthrough()

export const agentBResultSchema = z
  .object({
    contract_version: z.literal('agent_b_result_v1'),
    case_id: z.string().min(1),
    seq: z.number().int().min(1),
    snapshot: snapshotLooseSchema,
    outcome: agentBOutcomeSchema.nullable(),
    strategy: agentBStrategyBundleSchema.nullable(),
    validation: validationSchema,
    meta: metaSchema,
  })
  .passthrough()

export const agentBWhatIfSchema = z
  .object({
    preset: z.string().optional(),
    before: z.record(z.string(), z.unknown()),
    after: z.record(z.string(), z.unknown()),
    diff: z.record(z.string(), z.unknown()),
    response: z.record(z.string(), z.unknown()),
    outcomes: z
      .object({
        before: agentBOutcomeSchema,
        after: agentBOutcomeSchema,
      })
      .optional(),
    outcome_errors: z.record(z.string(), z.unknown()).optional(),
  })
  .passthrough()

export const agentBHealthSchema = z
  .object({
    ok: z.boolean(),
    service: z.string(),
    contract_version: z.string(),
  })
  .passthrough()

export type AgentBOutcome = z.infer<typeof agentBOutcomeSchema>
export type AgentBStrategy = z.infer<typeof strategySchema>
export type AgentBStrategyBundle = z.infer<typeof agentBStrategyBundleSchema>
export type AgentBMainRisk = AgentBStrategyBundle['main_risk']
export type AgentBSecondaryRisk = AgentBStrategyBundle['secondary_risks'][number]
export type AgentBValidation = z.infer<typeof validationSchema>
export type AgentBMeta = z.infer<typeof metaSchema>
export type AgentBResult = z.infer<typeof agentBResultSchema>
export type AgentBWhatIfResult = z.infer<typeof agentBWhatIfSchema>
export type AgentBHealth = z.infer<typeof agentBHealthSchema>
export type AgentBPriorityBand = z.infer<typeof priorityBandSchema>
export type AgentBPriorityRule = z.infer<typeof priorityRuleSchema>
export type AgentBStrategyMode = AgentBStrategyBundle['mode']
