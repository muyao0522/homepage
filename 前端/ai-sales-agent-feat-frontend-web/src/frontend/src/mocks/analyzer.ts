import type {
  AnalysisBundle,
  ChangeValue,
  EvidenceItem,
  FeatureRecord,
  OutcomeLabel,
  OutcomePrediction,
  RiskEntry,
  RiskKey,
  RiskLevel,
  RiskSnapshot,
  ScenarioPatch,
  ScenarioResult,
  Strategy,
  StrategyBundle,
} from '@/types/domain'
import { RISK_KEYS, RISK_LABELS } from '@/types/domain'

const PATTERNS: Record<RiskKey, RegExp> = {
  budget: /预算|审批|额度|上会|跨年|冻结|费用|报价|采购资金|财政/,
  decision_chain: /决策人|决策链|评审|法务|采购|拍板|回避|审批角色|会签|分管|总裁|决策层/,
  competition: /竞品|友商|比价|自研|选型|价格|招标|中标|供应商/,
  timeline: /进度|延期|延迟|里程碑|时间|周期|优先级|节点|上线|排期/,
  relationship: /关键人|调岗|口头支持|会议取消|态度|响应|推动人|离职|观望|配合/,
}

const CRITICAL_PATTERNS: Record<RiskKey, RegExp> = {
  budget: /冻结|取消|没有预算|预算未批|资金未批|砍掉|不批/,
  decision_chain: /调岗|离职|否决|反对|绕开|不参与|换人/,
  competition: /中标|已签约|独家|锁定|已选型|确定采购/,
  timeline: /来不及|推迟到明年|延期三|无法交付|节点取消/,
  relationship: /调岗|离职|拒绝|不再推进|取消合作|失联/,
}

const HIGH_PATTERNS: Record<RiskKey, RegExp> = {
  budget: /暂停|未批|未确认|待批|额度不足|缩减/,
  decision_chain: /未确认|未接触|未排期|多头|分歧|观望/,
  competition: /试点|测试|比选|短名单|介入/,
  timeline: /推迟|延期|压缩|提前|紧张/,
  relationship: /观望|变慢|推后|条件式|担心/,
}

const GAPS: Record<RiskKey, string[]> = {
  budget: ['预算归属专项', '批复预计日期', '金额上限', '超过多少需上会'],
  decision_chain: ['最终决策人', '评审/采购/法务参与情况', '审批节点与排期'],
  competition: ['竞品名称与进展', '客户比选标准', '是否存在自研方案'],
  timeline: ['客户要求节点', '关键前置条件', '安全/采购审查周期'],
  relationship: ['关键推动人是否在岗', '下一次沟通安排', '内部支持是否书面化'],
}

const CLAIMS: Record<RiskKey, { present: string; uncertain: string; absent: string }> = {
  budget: {
    present: '预算审批出现受阻信号，需确认额度、归属与上会时间。',
    uncertain: '当前资料未明确预算归属与批复进度，暂不能视为预算已落实。',
    absent: '当前未发现预算受阻信号，但仍需书面批复确认。',
  },
  decision_chain: {
    present: '决策链出现缺口信号，关键审批角色或路径尚未确认。',
    uncertain: '最终决策人与审批路径尚未明确，需补齐决策链信息。',
    absent: '当前未发现决策链受阻信号。',
  },
  competition: {
    present: '客户侧出现其他供应商或替代方案信号，需要建立差异化证据。',
    uncertain: '竞品进展不明确，不能据此判断无竞争。',
    absent: '当前未发现竞品介入信号。',
  },
  timeline: {
    present: '客户要求节点与当前前置条件存在不匹配，存在延期风险。',
    uncertain: '关键节点或前置条件尚不明确，进度存在不确定性。',
    absent: '当前节点与前置条件基本匹配。',
  },
  relationship: {
    present: '客户推进节奏或关键人状态出现变化，需修复关系与内部支持。',
    uncertain: '关键人态度与推动力度尚不明确。',
    absent: '当前客户推进节奏正常。',
  },
}

function toText(value: ChangeValue): string {
  if (value === null) return ''
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.join('、')
  return Object.entries(value)
    .map(([k, v]) => `${k}：${v}`)
    .join('；')
}

function featureText(feature: FeatureRecord): string {
  return [
    ...feature.changes.map((c) => `${c.label} ${toText(c.new)} ${c.evidence}`),
    ...feature.new_facts,
  ].join(' ')
}

function prefixText(prefix: FeatureRecord[]): string {
  return prefix.slice(-3).map(featureText).join(' ')
}

function collectEvidence(prefix: FeatureRecord[], key: RiskKey): EvidenceItem[] {
  const pattern = PATTERNS[key]
  const result: EvidenceItem[] = []
  for (let i = prefix.length - 1; i >= 0 && result.length < 2; i -= 1) {
    const feature = prefix[i]
    for (let j = feature.changes.length - 1; j >= 0 && result.length < 2; j -= 1) {
      const change = feature.changes[j]
      const haystack = `${change.label} ${toText(change.new)} ${change.evidence}`
      if (pattern.test(haystack) && change.evidence.trim()) {
        result.push({
          seq: feature.seq,
          field: change.field,
          quote: change.evidence.slice(0, 300),
        })
      }
    }
  }
  return result
}

function levelFor(key: RiskKey, text: string, present: boolean): RiskLevel {
  if (!present) return 'low'
  if (CRITICAL_PATTERNS[key].test(text)) return 'critical'
  if (HIGH_PATTERNS[key].test(text)) return 'high'
  return 'medium'
}

function buildRiskEntry(key: RiskKey, prefix: FeatureRecord[], text: string): RiskEntry {
  const evidence = collectEvidence(prefix, key)
  const hit = PATTERNS[key].test(text)
  const present = hit && evidence.length > 0
  const status = present
    ? 'present'
    : hit
      ? 'uncertain'
      : key === 'budget' || key === 'decision_chain'
        ? 'uncertain'
        : 'absent'
  const level = levelFor(key, text, present)
  const claims = CLAIMS[key]
  const claim =
    status === 'present'
      ? claims.present
      : status === 'uncertain'
        ? claims.uncertain
        : claims.absent
  return {
    status,
    level: status === 'present' ? level : status === 'uncertain' ? 'medium' : 'low',
    claim,
    evidence,
    gaps: status === 'absent' ? [] : [...GAPS[key]],
  }
}

export function buildSnapshot(feature: FeatureRecord, prefix: FeatureRecord[]): RiskSnapshot {
  const text = prefixText(prefix)
  const risks = Object.fromEntries(
    RISK_KEYS.map((key) => [key, buildRiskEntry(key, prefix, text)]),
  ) as Record<RiskKey, RiskEntry>

  return {
    case_id: feature.case_id,
    seq: feature.seq,
    context: {
      stage: feature.stage_after,
      cadence: feature.cadence,
    },
    risks,
    summary: {
      present: RISK_KEYS.filter((key) => risks[key].status === 'present').length,
      uncertain: RISK_KEYS.filter((key) => risks[key].status === 'uncertain').length,
    },
  }
}

const LEVEL_PENALTY: Record<RiskLevel, number> = {
  low: 1,
  medium: 2,
  high: 3,
  critical: 4,
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}

export function predictOutcome(snapshot: RiskSnapshot): OutcomePrediction {
  let penalty = 0
  for (const key of RISK_KEYS) {
    const risk = snapshot.risks[key]
    if (risk.status === 'present') penalty += LEVEL_PENALTY[risk.level]
    else if (risk.status === 'uncertain') penalty += 0.5
  }
  const probWin = clamp(0.92 - penalty * 0.055, 0.03, 0.95)
  const pred: OutcomeLabel =
    probWin >= 0.65
      ? '赢单'
      : probWin >= 0.5
        ? '延期'
        : probWin >= 0.35
          ? '停滞'
          : probWin >= 0.2
            ? '暂停'
            : '丢单'

  return {
    case_id: snapshot.case_id,
    seq: snapshot.seq,
    pred_outcome: pred,
    prob_win: Math.round(probWin * 100) / 100,
  }
}

export function analyzeCase(caseId: string, features: FeatureRecord[]): AnalysisBundle {
  const sorted = [...features].sort((a, b) => a.seq - b.seq)
  const risks: RiskSnapshot[] = []
  const outcomes: OutcomePrediction[] = []
  for (let i = 0; i < sorted.length; i += 1) {
    const snapshot = buildSnapshot(sorted[i], sorted.slice(0, i + 1))
    risks.push(snapshot)
    outcomes.push(predictOutcome(snapshot))
  }
  return {
    caseId,
    risks,
    outcomes,
    meta: {
      modelName: '前端 Mock 规则引擎',
      modelVersion: 'mock-1.0',
      promptVersion: 'n/a',
      generatedAt: new Date().toISOString(),
      mode: 'rule',
    },
  }
}

function strategyA(key: RiskKey): Strategy {
  const actions: Strategy['actions'] = [
    {
      owner: '销售负责人',
      dueInDays: 3,
      target: '客户对接人',
      action: `围绕${RISK_LABELS[key]}安排一次专项确认，明确当前状态与责任人`,
      result: '拿到书面或可复述的确认结论',
    },
    {
      owner: '销售负责人',
      dueInDays: 7,
      target: '客户决策/审批角色',
      action: '把确认结论同步到下一次拜访提纲，并约定复核时间',
      result: '形成下一次会议议程与时间点',
    },
  ]
  return {
    id: 'A',
    targetRisk: key,
    title: `加速确认：先补齐${RISK_LABELS[key]}事实`,
    summary: `优先解决${RISK_LABELS[key]}的信息缺口，避免在不确定状态下继续投入。`,
    actions,
    conditions: ['客户仍愿意安排沟通', '关键角色可被约到'],
    benefits: ['最快降低信息不确定性', '为后续方案与报价提供依据'],
    costs: ['需要协调客户多个角色', '短期可能暴露项目阻力'],
    newRisks: ['过早追问预算可能引起客户反感'],
    validationSignals: ['拿到明确责任人与时间点', '客户主动提供内部材料'],
    stopConditions: ['连续两次无法约到关键角色', '客户明确表示暂缓'],
  }
}

function strategyB(key: RiskKey): Strategy {
  const actions: Strategy['actions'] = [
    {
      owner: '售前/方案负责人',
      dueInDays: 5,
      target: '客户业务与技术团队',
      action: `用一个小范围试点或验证动作证明${RISK_LABELS[key]}可控`,
      result: '形成可量化的验证结果',
    },
    {
      owner: '销售负责人',
      dueInDays: 10,
      target: '客户内部推动者',
      action: '用验证结果换取内部支持，再推动审批或决策',
      result: '获得内部推动者明确的下一步承诺',
    },
  ]
  return {
    id: 'B',
    targetRisk: key,
    title: `以证据换空间：先做小范围验证`,
    summary: `不直接硬推${RISK_LABELS[key]}，先用可验证结果降低客户决策顾虑。`,
    actions,
    conditions: ['客户愿意提供试用条件', '团队可投入售前资源'],
    benefits: ['建立技术/业务证据', '绕开短期审批僵局'],
    costs: ['占用售前与交付资源', '试点周期可能拉长'],
    newRisks: ['试点范围失控导致成本上升'],
    validationSignals: ['客户同意设定验证指标', '验证结果被客户内部引用'],
    stopConditions: ['客户不愿投入验证资源', '验证指标无法达成'],
  }
}

export function buildStrategies(snapshot: RiskSnapshot, forcedKey?: RiskKey): StrategyBundle {
  const ranked = RISK_KEYS.filter((key) => snapshot.risks[key].status === 'present').sort(
    (a, b) => LEVEL_PENALTY[snapshot.risks[b].level] - LEVEL_PENALTY[snapshot.risks[a].level],
  )
  const mainRisk = forcedKey ?? ranked[0] ?? 'budget'
  const risk = snapshot.risks[mainRisk]
  return {
    caseId: snapshot.case_id,
    seq: snapshot.seq,
    mainRisk,
    strategies: [strategyA(mainRisk), strategyB(mainRisk)],
    recommended: risk.level === 'critical' || risk.level === 'high' ? 'A' : 'B',
    pending: risk.gaps,
  }
}

function cloneRisks(snapshot: RiskSnapshot): Record<RiskKey, RiskEntry> {
  return JSON.parse(JSON.stringify(snapshot.risks)) as Record<RiskKey, RiskEntry>
}

function applyPatch(risks: Record<RiskKey, RiskEntry>, patch: ScenarioPatch): string[] {
  const notes: string[] = []
  if (patch.budgetStatus === 'approved') {
    risks.budget = {
      ...risks.budget,
      status: 'absent',
      level: 'low',
      claim: '模拟条件：预算已获批复。',
      evidence: [],
      gaps: [],
    }
    notes.push('预算风险下降')
  }
  if (patch.budgetStatus === 'rejected') {
    risks.budget = {
      ...risks.budget,
      status: 'present',
      level: 'critical',
      claim: '模拟条件：预算被否决，项目可能终止。',
      gaps: ['是否有替代预算来源', '是否可以延后申请'],
    }
    notes.push('预算风险升至极高')
  }
  if (patch.decisionAttitude === 'supportive') {
    risks.decision_chain = {
      ...risks.decision_chain,
      status: 'absent',
      level: 'low',
      claim: '模拟条件：关键决策人明确支持。',
      evidence: [],
      gaps: [],
    }
    notes.push('决策链风险下降')
  }
  if (patch.decisionAttitude === 'opposed') {
    risks.decision_chain = {
      ...risks.decision_chain,
      status: 'present',
      level: 'critical',
      claim: '模拟条件：关键决策人明确反对。',
      gaps: ['反对原因', '是否有替代决策路径'],
    }
    notes.push('决策链风险升至极高')
  }
  if (patch.competitorProgress === 'none') {
    risks.competition = {
      ...risks.competition,
      status: 'absent',
      level: 'low',
      claim: '模拟条件：竞品未介入。',
      evidence: [],
      gaps: [],
    }
    notes.push('竞争风险下降')
  }
  if (patch.competitorProgress === 'shortlisted') {
    risks.competition = {
      ...risks.competition,
      status: 'present',
      level: 'high',
      claim: '模拟条件：竞品进入短名单。',
      gaps: ['竞品报价', '客户比选标准'],
    }
    notes.push('竞争风险上升')
  }
  if (patch.deadline) {
    risks.timeline = {
      ...risks.timeline,
      status: 'present',
      level: 'high',
      claim: `模拟条件：客户要求节点调整为 ${patch.deadline}。`,
      gaps: ['新节点下的关键前置条件', '审批周期是否足够'],
    }
    notes.push('时间风险上升')
  }
  if (patch.keyPersonChange) {
    risks.relationship = {
      ...risks.relationship,
      status: 'present',
      level: 'high',
      claim: '模拟条件：关键推动人发生变动。',
      gaps: ['新负责人态度', '交接进度'],
    }
    notes.push('客户关系风险上升')
  }
  return notes
}

export function runScenario(snapshot: RiskSnapshot, patch: ScenarioPatch): ScenarioResult {
  const risks = cloneRisks(snapshot)
  const notes = applyPatch(risks, patch)
  const variant: RiskSnapshot = {
    ...snapshot,
    risks,
    summary: {
      patch: notes,
    },
  }
  const beforeOutcome = predictOutcome(snapshot)
  const afterOutcome = predictOutcome(variant)

  const changed: ScenarioResult['diff']['changed'] = []
  const unchanged: ScenarioResult['diff']['unchanged'] = []
  for (const key of RISK_KEYS) {
    const before = snapshot.risks[key]
    const after = risks[key]
    if (
      before.status !== after.status ||
      before.level !== after.level ||
      before.claim !== after.claim
    ) {
      changed.push({
        key,
        before: { status: before.status, level: before.level, claim: before.claim },
        after: { status: after.status, level: after.level, claim: after.claim },
        reason: notes.join('；') || '模拟条件变化',
      })
    } else {
      unchanged.push({
        key,
        state: { status: before.status, level: before.level, claim: before.claim },
      })
    }
  }

  const beforeMain = buildStrategies(snapshot).mainRisk
  const afterMain = buildStrategies(variant).mainRisk

  return {
    baseline: snapshot,
    variant,
    diff: {
      changed,
      unchanged,
      outcomeBefore: beforeOutcome.pred_outcome,
      outcomeAfter: afterOutcome.pred_outcome,
      strategyChanged: beforeMain !== afterMain,
      strategyNote:
        beforeMain !== afterMain
          ? `主风险由「${RISK_LABELS[beforeMain]}」变为「${RISK_LABELS[afterMain]}」`
          : '主风险未变化',
      summary: notes.length > 0 ? notes.join('；') : '未选择有效变体条件',
    },
    patch,
    strategiesAfter: buildStrategies(variant),
  }
}
