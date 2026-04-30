import { defineStore } from 'pinia'
import { ref } from 'vue'
import { cameraApi } from '@/utils/api'

export const useCameraStore = defineStore('camera', () => {
  const cameras = ref([])
  const loading = ref(false)
  const currentCamera = ref(null)
  const currentRoomFilter = ref('')

  async function fetchCameras(room = currentRoomFilter.value) {
    currentRoomFilter.value = typeof room === 'string' ? room : ''
    loading.value = true
    try {
      cameras.value = await cameraApi.getAll(currentRoomFilter.value || undefined)
    } catch (error) {
      console.error('获取摄像头列表失败:', error)
    } finally {
      loading.value = false
    }
  }

  async function createCamera(data) {
    try {
      const camera = await cameraApi.create(data)
      cameras.value.push(camera)
      return camera
    } catch (error) {
      console.error('创建摄像头失败:', error)
      throw error
    }
  }

  async function bulkUpsert(items) {
    try {
      const result = await cameraApi.bulkUpsert(items)
      await fetchCameras()
      return result
    } catch (error) {
      console.error('批量导入摄像头失败:', error)
      throw error
    }
  }

  async function updateCamera(id, data) {
    try {
      const camera = await cameraApi.update(id, data)
      const index = cameras.value.findIndex(c => c.id === id)
      if (index !== -1) {
        cameras.value[index] = camera
      }
      return camera
    } catch (error) {
      console.error('更新摄像头失败:', error)
      throw error
    }
  }

  async function deleteCamera(id) {
    try {
      await cameraApi.delete(id)
      cameras.value = cameras.value.filter(c => c.id !== id)
    } catch (error) {
      console.error('删除摄像头失败:', error)
      throw error
    }
  }

  async function startAnalysis(id) {
    try {
      await cameraApi.startAnalysis(id)
      const camera = cameras.value.find(c => c.id === id)
      if (camera) {
        camera.status = 'analyzing'
      }
    } catch (error) {
      console.error('启动分析失败:', error)
      throw error
    }
  }

  async function bulkStartAnalysis(ids) {
    try {
      const result = await cameraApi.bulkStartAnalysis(ids)
      await fetchCameras()
      return result
    } catch (error) {
      console.error('批量启动分析失败:', error)
      throw error
    }
  }

  async function stopAnalysis(id) {
    try {
      await cameraApi.stopAnalysis(id)
      const camera = cameras.value.find(c => c.id === id)
      if (camera) {
        camera.status = 'online'
      }
    } catch (error) {
      console.error('停止分析失败:', error)
      throw error
    }
  }

  async function bulkStopAnalysis(ids) {
    try {
      const result = await cameraApi.bulkStopAnalysis(ids)
      await fetchCameras()
      return result
    } catch (error) {
      console.error('批量停止分析失败:', error)
      throw error
    }
  }

  async function bulkCaptureWaterLeakBaselines(ids, operator = '') {
    try {
      const result = await cameraApi.bulkCaptureWaterLeakBaselines(ids, operator)
      await fetchCameras()
      return result
    } catch (error) {
      console.error('批量采集积水基线失败:', error)
      throw error
    }
  }

  async function bulkClearWaterLeakBaselines(ids, operator = '') {
    try {
      const result = await cameraApi.bulkClearWaterLeakBaselines(ids, operator)
      await fetchCameras()
      return result
    } catch (error) {
      console.error('批量清除积水基线失败:', error)
      throw error
    }
  }

  async function getWaterLeakCommissioningSummary(ids) {
    try {
      return await cameraApi.getWaterLeakCommissioningSummary(ids)
    } catch (error) {
      console.error('获取积水调试摘要失败:', error)
      throw error
    }
  }

  async function saveWaterLeakAcceptanceReport(report) {
    try {
      return await cameraApi.saveWaterLeakAcceptanceReport(report)
    } catch (error) {
      console.error('Save water acceptance report failed:', error)
      throw error
    }
  }

  async function listWaterLeakAcceptanceReports() {
    try {
      return await cameraApi.listWaterLeakAcceptanceReports()
    } catch (error) {
      console.error('Load water acceptance report history failed:', error)
      throw error
    }
  }

  async function getWaterLeakAcceptanceReport(reportId) {
    try {
      return await cameraApi.getWaterLeakAcceptanceReport(reportId)
    } catch (error) {
      console.error('Load water acceptance report failed:', error)
      throw error
    }
  }

  async function deleteWaterLeakAcceptanceReport(reportId) {
    try {
      return await cameraApi.deleteWaterLeakAcceptanceReport(reportId)
    } catch (error) {
      console.error('Delete water acceptance report failed:', error)
      throw error
    }
  }

  async function cleanupWaterLeakAcceptanceReports(payload = {}) {
    try {
      return await cameraApi.cleanupWaterLeakAcceptanceReports(payload)
    } catch (error) {
      console.error('Cleanup water acceptance reports failed:', error)
      throw error
    }
  }

  async function captureAnnotationSample(id, data) {
    try {
      return await cameraApi.captureAnnotationSample(id, data)
    } catch (error) {
      console.error('Capture annotation sample failed:', error)
      throw error
    }
  }

  return {
    cameras,
    loading,
    currentCamera,
    fetchCameras,
    createCamera,
    bulkUpsert,
    updateCamera,
    deleteCamera,
    startAnalysis,
    stopAnalysis,
    bulkStartAnalysis,
    bulkStopAnalysis,
    bulkCaptureWaterLeakBaselines,
    bulkClearWaterLeakBaselines,
    getWaterLeakCommissioningSummary,
    saveWaterLeakAcceptanceReport,
    listWaterLeakAcceptanceReports,
    getWaterLeakAcceptanceReport,
    deleteWaterLeakAcceptanceReport,
    cleanupWaterLeakAcceptanceReports,
    captureAnnotationSample
  }
})
