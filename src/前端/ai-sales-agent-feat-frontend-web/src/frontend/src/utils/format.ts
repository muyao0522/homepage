import dayjs from 'dayjs'
import type { ChangeValue } from '@/types/domain'

export function formatDate(value?: string): string {
  if (!value) return '—'
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('YYYY-MM-DD') : value
}

export function formatDateTime(value?: string): string {
  if (!value) return '—'
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('YYYY-MM-DD HH:mm') : value
}

export function formatPercent(value?: number): string {
  if (value === undefined || Number.isNaN(value)) return '—'
  return `${Math.round(value * 100)}%`
}

/**
 * 记录序号（seq）与拜访次数（after_visit）分开展示。
 * 两者不等时给出双标注；相等时只显示记录序号，避免重复。
 */
export function formatSeqVisit(seq?: number, afterVisit?: number): string {
  if (!seq || seq <= 0) return '—'
  if (afterVisit && afterVisit > 0 && afterVisit !== seq) {
    return `第 ${seq} 条记录 · 第 ${afterVisit} 次拜访`
  }
  return `第 ${seq} 条记录`
}

export function formatChangeValue(value: ChangeValue): string {
  if (value === null) return '首次出现'
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.join('、')
  return Object.entries(value)
    .map(([key, val]) => `${key}：${val}`)
    .join('；')
}
