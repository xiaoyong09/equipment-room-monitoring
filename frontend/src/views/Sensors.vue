<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">传感器管理</h2>
      <el-button type="primary" @click="showAddDialog">
        <el-icon><Plus /></el-icon>
        添加传感器
      </el-button>
    </div>

    <div class="table-container">
      <el-table :data="sensors" v-loading="loading">
        <el-table-column prop="name" label="名称" min-width="180" />
        <el-table-column prop="sensor_type" label="类型" width="120">
          <template #default="{ row }">
            {{ getSensorTypeText(row.sensor_type) }}
          </template>
        </el-table-column>
        <el-table-column prop="current_value" label="当前值" width="140">
          <template #default="{ row }">
            {{ row.current_value !== null ? `${row.current_value}${row.unit || ''}` : '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="room" label="机房" width="120" />
        <el-table-column prop="location" label="位置" min-width="160" />
        <el-table-column prop="status" label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="getStatusTag(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="viewHistory(row)">历史</el-button>
            <el-button size="small" @click="editSensor(row)">编辑</el-button>
            <el-popconfirm title="确定删除该传感器吗？" @confirm="deleteSensor(row.id)">
              <template #reference>
                <el-button type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="dialogVisible" :title="isEdit ? '编辑传感器' : '添加传感器'" width="520px">
      <el-form :model="form" label-width="110px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="类型" required>
          <el-select v-model="form.sensor_type" placeholder="请选择">
            <el-option label="温度" value="temperature" />
            <el-option label="湿度" value="humidity" />
            <el-option label="漏水" value="water_leak" />
            <el-option label="烟感" value="smoke" />
            <el-option label="门磁" value="door" />
            <el-option label="红外" value="infrared" />
            <el-option label="电力" value="power" />
            <el-option label="UPS" value="ups" />
            <el-option label="空调" value="ac" />
          </el-select>
        </el-form-item>
        <el-form-item label="设备序列号">
          <el-input v-model="form.device_serial" />
        </el-form-item>
        <el-form-item label="单位">
          <el-input v-model="form.unit" />
        </el-form-item>
        <el-form-item label="机房">
          <el-input v-model="form.room" />
        </el-form-item>
        <el-form-item label="位置">
          <el-input v-model="form.location" />
        </el-form-item>
        <el-form-item label="警告下限">
          <el-input-number v-model="form.warning_low" :precision="1" />
        </el-form-item>
        <el-form-item label="警告上限">
          <el-input-number v-model="form.warning_high" :precision="1" />
        </el-form-item>
        <el-form-item label="严重下限">
          <el-input-number v-model="form.critical_low" :precision="1" />
        </el-form-item>
        <el-form-item label="严重上限">
          <el-input-number v-model="form.critical_high" :precision="1" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitForm">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="historyVisible" :title="historyDialogTitle" width="760px">
      <div ref="historyChart" style="height: 320px;"></div>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElInputNumber,
  ElOption,
  ElPopconfirm,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElMessage
} from 'element-plus'
import { useSensorStore } from '@/stores/sensor'
import { echarts } from '@/utils/echarts'

const sensorStore = useSensorStore()
const loading = computed(() => sensorStore.loading)
const sensors = computed(() => sensorStore.sensors)

const dialogVisible = ref(false)
const historyVisible = ref(false)
const historyDialogTitle = ref('历史数据')
const isEdit = ref(false)
const editId = ref(null)
const historyChart = ref(null)
let chart = null

const form = ref({
  name: '',
  sensor_type: 'temperature',
  device_serial: '',
  unit: '',
  room: '',
  location: '',
  warning_low: null,
  warning_high: null,
  critical_low: null,
  critical_high: null
})

function resetForm() {
  form.value = {
    name: '',
    sensor_type: 'temperature',
    device_serial: '',
    unit: '',
    room: '',
    location: '',
    warning_low: null,
    warning_high: null,
    critical_low: null,
    critical_high: null
  }
}

function showAddDialog() {
  isEdit.value = false
  editId.value = null
  resetForm()
  dialogVisible.value = true
}

function editSensor(sensor) {
  isEdit.value = true
  editId.value = sensor.id
  form.value = {
    name: sensor.name,
    sensor_type: sensor.sensor_type,
    device_serial: sensor.device_serial,
    unit: sensor.unit,
    room: sensor.room,
    location: sensor.location,
    warning_low: sensor.warning_low,
    warning_high: sensor.warning_high,
    critical_low: sensor.critical_low,
    critical_high: sensor.critical_high
  }
  dialogVisible.value = true
}

async function submitForm() {
  if (!form.value.name || !form.value.sensor_type) {
    ElMessage.warning('请填写名称和类型')
    return
  }

  try {
    if (isEdit.value) {
      await sensorStore.updateSensor(editId.value, form.value)
      ElMessage.success('更新成功')
    } else {
      await sensorStore.createSensor(form.value)
      ElMessage.success('添加成功')
    }
    dialogVisible.value = false
    await sensorStore.fetchSensors()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

async function deleteSensor(id) {
  try {
    await sensorStore.deleteSensor(id)
    ElMessage.success('删除成功')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除失败')
  }
}

async function viewHistory(sensor) {
  historyVisible.value = true
  historyDialogTitle.value = `${sensor.name} - 24小时历史数据`
  await nextTick()

  try {
    const history = await sensorStore.getHistory(sensor.id, 24, 100)
    if (!historyChart.value) {
      return
    }

    chart?.dispose()
    chart = echarts.init(historyChart.value)
    chart.setOption({
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'time' },
      yAxis: { type: 'value', name: sensor.unit || '' },
      series: [{
        name: sensor.name,
        type: 'line',
        smooth: true,
        data: history
          .slice()
          .reverse()
          .map(item => [item.timestamp, item.value])
      }]
    })
  } catch (error) {
    ElMessage.error('获取历史数据失败')
  }
}

function getSensorTypeText(type) {
  const map = {
    temperature: '温度',
    humidity: '湿度',
    water_leak: '漏水',
    smoke: '烟感',
    door: '门磁',
    infrared: '红外',
    power: '电力',
    ups: 'UPS',
    ac: '空调'
  }
  return map[type] || type
}

function getStatusTag(status) {
  const map = { online: 'success', offline: 'info', low_battery: 'warning', error: 'danger' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { online: '在线', offline: '离线', low_battery: '低电量', error: '异常' }
  return map[status] || status
}

onMounted(() => {
  sensorStore.fetchSensors()
})
</script>
