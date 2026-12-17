import dayjs from 'dayjs'
import type { CaseSummary, FeatureRecord } from '@/types/domain'
import { featureRecordSchema } from '@/api/schemas'

export interface CustomCaseRecord {
  caseId: string
  displayName: string
  customer?: string
  features: FeatureRecord[]
  createdAt: string
}

const STORAGE_KEY = 'sg_custom_cases_v1'

function readAll(): CustomCaseRecord[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) return []
    return parsed
      .map((item) => item as CustomCaseRecord)
      .filter((item) => item && item.caseId && Array.isArray(item.features))
      .map((item) => ({
        ...item,
        features: item.features
          .map((feature) => featureRecordSchema.safeParse(feature))
          .filter((result) => result.success)
          .map((result) => result.data as FeatureRecord)
          .sort((a, b) => a.seq - b.seq),
      }))
      .filter((item) => item.features.length > 0)
  } catch {
    return []
  }
}

function writeAll(records: CustomCaseRecord[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(records))
}

export function listCustomCases(): CustomCaseRecord[] {
  return readAll()
}

export function getCustomCase(caseId: string): CustomCaseRecord | undefined {
  return readAll().find((item) => item.caseId === caseId)
}

export function isCustomCase(caseId: string): boolean {
  return caseId.startsWith('custom_') || Boolean(getCustomCase(caseId))
}

export function saveCustomCase(record: CustomCaseRecord): void {
  const records = readAll().filter((item) => item.caseId !== record.caseId)
  writeAll([record, ...records])
}

export function updateCustomCaseMeta(
  caseId: string,
  patch: { displayName?: string; customer?: string },
): void {
  const records = readAll().map((item) =>
    item.caseId === caseId
      ? {
          ...item,
          displayName: patch.displayName?.trim() || item.displayName,
          customer: patch.customer?.trim() || item.customer,
        }
      : item,
  )
  writeAll(records)
}

export function deleteCustomCase(caseId: string): void {
  removeCustomCase(caseId)
}

function diffDays(from: string, to: string): number {
  const diff = dayjs(to).diff(dayjs(from), 'day')
  return Number.isFinite(diff) ? Math.max(0, diff) : 0
}

function normalizeFeatures(features: FeatureRecord[]): FeatureRecord[] {
  const sorted = [...features].sort((a, b) => a.seq - b.seq)
  const firstDate = sorted[0]?.date
  return sorted.map((feature, index) => {
    const previous = sorted[index - 1]
    const seq = index + 1
    const daysSinceFirst = firstDate ? diffDays(firstDate, feature.date) : 0
    const daysSinceLast = feature.changes.length
      ? 0
      : previous
        ? previous.cadence.days_since_last_change + diffDays(previous.date, feature.date)
        : 0
    return {
      ...feature,
      seq,
      after_visit: seq,
      cadence: {
        days_since_last_change: daysSinceLast,
        days_since_first: daysSinceFirst,
        changes_count: feature.changes.length,
      },
    }
  })
}

export function updateCustomVisit(caseId: string, seq: number, feature: FeatureRecord): void {
  const record = getCustomCase(caseId)
  if (!record) throw new Error('自定义商机不存在')
  const exists = record.features.some((item) => item.seq === seq)
  if (!exists) throw new Error(`第 ${seq} 次拜访不存在`)
  const features = record.features.map((item) =>
    item.seq === seq ? { ...feature, seq, after_visit: seq } : item,
  )
  saveCustomCase({ ...record, features: normalizeFeatures(features) })
}

export function deleteCustomVisit(caseId: string, seq: number): void {
  const record = getCustomCase(caseId)
  if (!record) throw new Error('自定义商机不存在')
  const features = normalizeFeatures(record.features.filter((item) => item.seq !== seq))
  if (!features.length) {
    removeCustomCase(caseId)
    return
  }
  saveCustomCase({ ...record, features })
}

export function removeCustomCase(caseId: string): void {
  writeAll(readAll().filter((item) => item.caseId !== caseId))
}

export function customCaseSummaries(): CaseSummary[] {
  return readAll()
    .map((item) => {
      const features = [...item.features].sort((a, b) => a.seq - b.seq)
      const first = features[0]
      const last = features[features.length - 1]
      return {
        caseId: item.caseId,
        split: 'custom' as const,
        seqCount: features.length,
        firstDate: first?.date ?? '—',
        lastDate: last?.date ?? '—',
        latestStage: last?.stage_after ?? '需求确认',
        hasLabels: false,
        displayName: item.displayName,
        customer: item.customer,
        isCustom: true,
      }
    })
    .sort((a, b) => b.caseId.localeCompare(a.caseId))
}
