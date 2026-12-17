import type { AnalysisBundle, RiskSnapshot, ScenarioResult, StrategyBundle } from '@/types/domain'
import { RISK_KEYS, RISK_LABELS } from '@/types/domain'
import { validateOutcome, validateSnapshot } from '@/api/schemas'
import { formatDateTime, formatPercent } from '@/utils/format'

export function downloadText(
  filename: string,
  content: string,
  mime = 'text/plain;charset=utf-8',
): void {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

function csvEscape(value: string | number | undefined): string {
  if (value === undefined) return ''
  const text = String(value)
  return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

export function buildRiskJsonl(bundle: AnalysisBundle): string {
  return bundle.risks.map((snapshot) => JSON.stringify(snapshot)).join('\n') + '\n'
}

export function buildOutcomeCsv(bundle: AnalysisBundle): string {
  const header = 'case_id,seq,pred_outcome,prob_win'
  const rows = bundle.outcomes.map((outcome) =>
    [
      csvEscape(outcome.case_id),
      csvEscape(outcome.seq),
      csvEscape(outcome.pred_outcome),
      csvEscape(outcome.prob_win),
    ].join(','),
  )
  return [header, ...rows].join('\n') + '\n'
}

function riskLine(key: keyof RiskSnapshot['risks'], snapshot: RiskSnapshot): string {
  const entry = snapshot.risks[key]
  const evidence = entry.evidence
    .map(
      (item) => `  - 第 ${item.seq} 条记录${item.field ? ` · ${item.field}` : ''}：“${item.quote}”`,
    )
    .join('\n')
  return [
    `### ${RISK_LABELS[key]}`,
    `- 状态：${entry.status}`,
    `- 等级：${entry.level}（参考）`,
    `- 结论：${entry.claim}`,
    `- 信息缺口：${entry.gaps.length ? entry.gaps.join(' / ') : '无'}`,
    evidence ? `- 证据：\n${evidence}` : '- 证据：无',
  ].join('\n')
}

export function buildReportMarkdown(
  bundle: AnalysisBundle,
  snapshot: RiskSnapshot,
  strategies?: StrategyBundle,
  scenario?: ScenarioResult,
): string {
  const sections: string[] = [
    `# 商机风险分析报告 · ${bundle.caseId}`,
    '',
    `- 截至第 ${snapshot.seq} 条记录`,
    `- 当前阶段：${snapshot.context.stage}`,
    `- 生成时间：${formatDateTime(bundle.meta.generatedAt)}`,
    `- 模型：${bundle.meta.providerName ?? bundle.meta.modelName} · ${bundle.meta.model ?? bundle.meta.modelName} / ${bundle.meta.modelVersion}`,
    `- Prompt：${bundle.meta.promptVersion} · 温度：${bundle.meta.temperature ?? '—'} · Token：${bundle.meta.tokens?.total ?? '—'} · 耗时：${bundle.meta.elapsedMs ?? '—'} ms`,
    `- 数据来源：${bundle.meta.mode === 'rule' ? '规则/Mock 演示' : bundle.meta.mode}`,
    '',
    '## 五类风险',
    '',
    ...RISK_KEYS.map((key) => riskLine(key, snapshot)),
    '',
  ]

  if (strategies) {
    sections.push('## 策略对比', '')
    for (const strategy of strategies.strategies) {
      sections.push(
        `### 策略 ${strategy.id}：${strategy.title}`,
        `- 主风险：${RISK_LABELS[strategy.targetRisk]}`,
        `- 适用条件：${strategy.conditions.join(' / ')}`,
        `- 收益：${strategy.benefits.join(' / ')}`,
        `- 代价：${strategy.costs.join(' / ')}`,
        `- 新风险：${strategy.newRisks.join(' / ')}`,
        `- 验证信号：${strategy.validationSignals.join(' / ')}`,
        `- 止损条件：${strategy.stopConditions.join(' / ')}`,
        '- 下一步行动：',
        ...strategy.actions.map(
          (action) =>
            `  - ${action.owner} 在 ${action.dueInDays} 天内对 ${action.target} ${action.action}，结果：${action.result}`,
        ),
        '',
      )
    }
    if (strategies.recommended) {
      sections.push(`推荐策略：${strategies.recommended}`, '')
    }
  }

  if (scenario) {
    sections.push(
      '## 情境复测',
      '',
      `- 变体：${scenario.diff.summary}`,
      `- 结局：${scenario.diff.outcomeBefore ?? '—'} → ${scenario.diff.outcomeAfter ?? '—'}`,
      `- 策略变化：${scenario.diff.strategyNote ?? '—'}`,
      '',
      '### 变化的风险',
      ...scenario.diff.changed.map(
        (change) =>
          `- ${RISK_LABELS[change.key]}：${change.before.status}/${change.before.level} → ${change.after.status}/${change.after.level}`,
      ),
      '',
      '### 未变化的风险',
      ...scenario.diff.unchanged.map(
        (item) => `- ${RISK_LABELS[item.key]}：${item.state.status}/${item.state.level}`,
      ),
      '',
    )
  }

  const outcome = bundle.outcomes.find((item) => item.seq === snapshot.seq)
  if (outcome) {
    sections.push(
      '## 结局预测',
      '',
      `- 预测：${outcome.pred_outcome}`,
      `- 赢单概率：${formatPercent(outcome.prob_win)}`,
      '- 提示：预测不是承诺，不代表客户已选型。',
      '',
    )
  }

  sections.push(
    '---',
    '本报告由前端演示系统生成，仅用于核对与展示；最终提交以 run_pipeline.py 产物为准。',
  )
  return sections.join('\n')
}

export function validateBundle(bundle: AnalysisBundle): string[] {
  const errors: string[] = []
  if (!bundle.risks.length) errors.push('风险结果为空')
  if (!bundle.outcomes.length) errors.push('结局结果为空')
  const riskSeqs = new Set(bundle.risks.map((item) => item.seq))
  for (const outcome of bundle.outcomes) {
    if (!riskSeqs.has(outcome.seq)) errors.push(`结局 seq=${outcome.seq} 缺少对应风险快照`)
    errors.push(...validateOutcome(outcome).map((message) => `结局 seq=${outcome.seq}：${message}`))
  }
  for (const snapshot of bundle.risks) {
    errors.push(
      ...validateSnapshot(snapshot).map((message) => `风险 seq=${snapshot.seq}：${message}`),
    )
  }
  return errors
}
