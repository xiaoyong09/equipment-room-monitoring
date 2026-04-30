import { defineStore } from 'pinia'
import { ref } from 'vue'
import { operationsApi, systemApi } from '@/utils/api'

export const useOperationsStore = defineStore('operations', () => {
  const loading = ref(false)
  const exporting = ref(false)
  const overview = ref({
    service: {},
    storage: {},
    cameras: [],
    sensors: [],
    gateways: [],
    offline_risks: {},
    water_acceptance: {
      summary: {},
      rooms: []
    }
  })

  async function fetchOverview() {
    loading.value = true
    try {
      overview.value = await operationsApi.getOverview()
      return overview.value
    } finally {
      loading.value = false
    }
  }

  async function exportDiagnostics() {
    exporting.value = true
    try {
      return await systemApi.exportDiagnostics()
    } finally {
      exporting.value = false
    }
  }

  return {
    loading,
    exporting,
    overview,
    fetchOverview,
    exportDiagnostics
  }
})
