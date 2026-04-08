import { defineStore } from 'pinia'
import { ref } from 'vue'
import { alarmApi } from '@/utils/api'

export const useAlarmStore = defineStore('alarm', () => {
  const alarms = ref([])
  const activeAlarms = ref([])
  const pendingAlarms = ref([])
  const loading = ref(false)
  const stats = ref(null)
  const total = ref(0)

  function normalizeAlarmResponse(response) {
    if (Array.isArray(response)) {
      return { items: response, total: response.length }
    }

    return {
      items: response?.items || [],
      total: response?.total || 0
    }
  }

  function upsertAlarm(list, alarm) {
    const index = list.findIndex(item => item.id === alarm.id)
    if (index === -1) {
      list.unshift(alarm)
      return false
    }

    list[index] = { ...list[index], ...alarm }
    return true
  }

  function removeAlarm(list, alarmId) {
    const index = list.findIndex(item => item.id === alarmId)
    if (index !== -1) {
      list.splice(index, 1)
    }
  }

  function syncRealtimeAlarm(alarm) {
    const existed = upsertAlarm(alarms.value, alarm)
    if (!existed) {
      total.value += 1
    }

    if (alarm.status === 'pending') {
      upsertAlarm(pendingAlarms.value, alarm)
      upsertAlarm(activeAlarms.value, alarm)
      return
    }

    removeAlarm(pendingAlarms.value, alarm.id)

    if (alarm.status === 'handling') {
      upsertAlarm(activeAlarms.value, alarm)
      return
    }

    removeAlarm(activeAlarms.value, alarm.id)
  }

  async function fetchAlarms(params = {}) {
    loading.value = true
    try {
      const response = await alarmApi.getAll(params)
      const normalized = normalizeAlarmResponse(response)
      alarms.value = normalized.items
      total.value = normalized.total
    } catch (error) {
      console.error('获取报警列表失败:', error)
    } finally {
      loading.value = false
    }
  }

  async function fetchActiveAlarms() {
    try {
      activeAlarms.value = await alarmApi.getActive()
    } catch (error) {
      console.error('获取活跃报警失败:', error)
    }
  }

  async function fetchPendingAlarms() {
    try {
      pendingAlarms.value = await alarmApi.getPending()
    } catch (error) {
      console.error('获取待处理报警失败:', error)
    }
  }

  async function handleAlarm(id, data) {
    try {
      await alarmApi.handle(id, data)
      const alarm = alarms.value.find(item => item.id === id)
      if (alarm) {
        alarm.status = 'handling'
        alarm.handler = data.handler
        removeAlarm(pendingAlarms.value, id)
        upsertAlarm(activeAlarms.value, alarm)
      }
    } catch (error) {
      console.error('处理报警失败:', error)
      throw error
    }
  }

  async function resolveAlarm(id, data) {
    try {
      await alarmApi.resolve(id, data)
      const alarm = alarms.value.find(item => item.id === id)
      if (alarm) {
        alarm.status = 'resolved'
        alarm.handler = data.handler
        alarm.handle_note = data.note
      }
      removeAlarm(activeAlarms.value, id)
      removeAlarm(pendingAlarms.value, id)
    } catch (error) {
      console.error('解决报警失败:', error)
      throw error
    }
  }

  async function closeAlarm(id) {
    try {
      await alarmApi.close(id)
      const alarm = alarms.value.find(item => item.id === id)
      if (alarm) {
        alarm.status = 'closed'
      }
      removeAlarm(activeAlarms.value, id)
      removeAlarm(pendingAlarms.value, id)
    } catch (error) {
      console.error('关闭报警失败:', error)
      throw error
    }
  }

  async function ignoreAlarm(id) {
    try {
      await alarmApi.ignore(id)
      const alarm = alarms.value.find(item => item.id === id)
      if (alarm) {
        alarm.status = 'ignored'
      }
      removeAlarm(activeAlarms.value, id)
      removeAlarm(pendingAlarms.value, id)
    } catch (error) {
      console.error('忽略报警失败:', error)
      throw error
    }
  }

  async function fetchStats(days = 30) {
    try {
      stats.value = await alarmApi.getStats(days)
    } catch (error) {
      console.error('获取报警统计失败:', error)
    }
  }

  function addAlarm(alarm) {
    syncRealtimeAlarm(alarm)
  }

  function applyRealtimeEvent(message) {
    if (!message?.type?.startsWith('alarm_') || !message.alarm) {
      return
    }

    syncRealtimeAlarm(message.alarm)
  }

  return {
    alarms,
    activeAlarms,
    pendingAlarms,
    loading,
    stats,
    total,
    fetchAlarms,
    fetchActiveAlarms,
    fetchPendingAlarms,
    handleAlarm,
    resolveAlarm,
    closeAlarm,
    ignoreAlarm,
    fetchStats,
    addAlarm,
    applyRealtimeEvent
  }
})
