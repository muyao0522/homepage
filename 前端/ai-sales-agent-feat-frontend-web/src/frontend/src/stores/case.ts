import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import type { CaseSummary, FeatureRecord } from '@/types/domain'
import { caseService } from '@/api/services'

export const useCaseStore = defineStore(
  'case',
  () => {
    const cases = ref<CaseSummary[]>([])
    const caseId = ref('')
    const features = ref<FeatureRecord[]>([])
    const selectedSeq = ref(0)
    const loading = ref(false)
    const error = ref('')

    const currentSummary = computed(() => cases.value.find((item) => item.caseId === caseId.value))
    const maxSeq = computed(() => features.value[features.value.length - 1]?.seq ?? 0)
    const minSeq = computed(() => features.value[0]?.seq ?? 0)
    const selectedFeature = computed(() =>
      features.value.find((feature) => feature.seq === selectedSeq.value),
    )
    const selectedAfterVisit = computed(() => selectedFeature.value?.after_visit)
    const selectedIndex = computed(() =>
      features.value.findIndex((feature) => feature.seq === selectedSeq.value),
    )
    const prefix = computed(() =>
      selectedIndex.value >= 0 ? features.value.slice(0, selectedIndex.value + 1) : [],
    )

    function setSeq(seq: number): void {
      if (!features.value.length) return
      const bounded = Math.min(maxSeq.value, Math.max(minSeq.value, Math.round(seq)))
      selectedSeq.value = bounded
    }

    function afterVisitOf(seq: number): number | undefined {
      return features.value.find((feature) => feature.seq === seq)?.after_visit
    }

    async function loadCases(force = false): Promise<void> {
      if (cases.value.length && !force) return
      loading.value = true
      error.value = ''
      try {
        cases.value = await caseService.list()
      } catch (err) {
        error.value = err instanceof Error ? err.message : '案例列表加载失败'
      } finally {
        loading.value = false
      }
    }

    async function loadCase(id: string, at?: number): Promise<void> {
      loading.value = true
      error.value = ''
      try {
        const records = await caseService.features(id)
        if (!records.length) throw new Error(`案例 ${id} 没有轨迹数据`)
        caseId.value = id
        features.value = records
        const target = at ?? records[records.length - 1].seq
        setSeq(target)
      } catch (err) {
        error.value = err instanceof Error ? err.message : `案例 ${id} 加载失败`
        features.value = []
        selectedSeq.value = 0
      } finally {
        loading.value = false
      }
    }

    return {
      cases,
      caseId,
      features,
      selectedSeq,
      loading,
      error,
      currentSummary,
      maxSeq,
      minSeq,
      selectedFeature,
      selectedAfterVisit,
      selectedIndex,
      prefix,
      setSeq,
      afterVisitOf,
      loadCases,
      loadCase,
    }
  },
  {
    persist: {
      pick: ['caseId', 'selectedSeq'],
    },
  },
)
