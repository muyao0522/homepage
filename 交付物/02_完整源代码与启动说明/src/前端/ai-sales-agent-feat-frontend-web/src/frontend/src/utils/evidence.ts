import type { EvidenceIntegrity, EvidenceItem, FeatureRecord } from '@/types/domain'

export function resolveEvidenceIntegrity(
  features: FeatureRecord[],
  cutoff: number,
  item: EvidenceItem,
): EvidenceIntegrity {
  if (item.seq > cutoff) return 'future'
  const quote = item.quote.trim()
  if (!quote) return 'not_found'

  for (const feature of features) {
    if (feature.seq > cutoff) continue
    for (const change of feature.changes) {
      const evidence = change.evidence.trim()
      if (!evidence) continue
      if (evidence.includes(quote) || quote.includes(evidence)) {
        return 'ok'
      }
    }
  }
  return 'not_found'
}
