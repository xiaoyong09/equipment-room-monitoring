import { defineStore } from 'pinia'
import { ref } from 'vue'
import { cameraApi } from '@/utils/api'

export const useCameraStore = defineStore('camera', () => {
  const cameras = ref([])
  const loading = ref(false)
  const currentCamera = ref(null)

  async function fetchCameras(room) {
    loading.value = true
    try {
      cameras.value = await cameraApi.getAll(room)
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
    captureAnnotationSample
  }
})
