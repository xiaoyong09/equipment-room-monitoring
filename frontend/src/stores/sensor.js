import { defineStore } from 'pinia'
import { ref } from 'vue'
import { sensorApi } from '@/utils/api'

export const useSensorStore = defineStore('sensor', () => {
  const sensors = ref([])
  const loading = ref(false)

  async function fetchSensors(room, gatewayId) {
    loading.value = true
    try {
      sensors.value = await sensorApi.getAll(room, gatewayId)
    } catch (error) {
      console.error('获取传感器列表失败:', error)
    } finally {
      loading.value = false
    }
  }

  async function createSensor(data) {
    try {
      const sensor = await sensorApi.create(data)
      sensors.value.push(sensor)
      return sensor
    } catch (error) {
      console.error('创建传感器失败:', error)
      throw error
    }
  }

  async function bulkUpsert(items) {
    try {
      const result = await sensorApi.bulkUpsert(items)
      await fetchSensors()
      return result
    } catch (error) {
      console.error('批量导入传感器失败:', error)
      throw error
    }
  }

  async function updateSensor(id, data) {
    try {
      const sensor = await sensorApi.update(id, data)
      const index = sensors.value.findIndex(s => s.id === id)
      if (index !== -1) {
        sensors.value[index] = sensor
      }
      return sensor
    } catch (error) {
      console.error('更新传感器失败:', error)
      throw error
    }
  }

  async function deleteSensor(id) {
    try {
      await sensorApi.delete(id)
      sensors.value = sensors.value.filter(s => s.id !== id)
    } catch (error) {
      console.error('删除传感器失败:', error)
      throw error
    }
  }

  async function getHistory(id, hours = 24, limit = 1000) {
    try {
      return await sensorApi.getHistory(id, hours, limit)
    } catch (error) {
      console.error('获取历史数据失败:', error)
      throw error
    }
  }

  async function bulkUpdateThresholds(ids, patch) {
    try {
      const result = await sensorApi.bulkUpdateThresholds(ids, patch)
      await fetchSensors()
      return result
    } catch (error) {
      console.error('批量修改阈值失败:', error)
      throw error
    }
  }

  return {
    sensors,
    loading,
    fetchSensors,
    createSensor,
    bulkUpsert,
    updateSensor,
    deleteSensor,
    getHistory,
    bulkUpdateThresholds
  }
})
