<template>
  <div class="page-container">
    <div class="page-header sensors-header">
      <div>
        <h2 class="page-title">传感器管理</h2>
        <div class="page-subtitle">支持批量导入与批量阈值修改</div>
      </div>
      <div class="header-actions">
        <el-button @click="importVisible = true">批量导入</el-button>
        <el-button type="primary" @click="showAddDialog">
          <el-icon><Plus /></el-icon>
          添加传感器
        </el-button>
      </div>
    </div>

    <div class="table-container">
      <div class="bulk-toolbar">
        <div class="bulk-toolbar__meta">已选择 {{ selectedIds.length }} 个传感器</div>
        <div class="bulk-toolbar__actions">
          <el-button @click="gatewayVisible = true">新增网关</el-button>
          <el-button :disabled="selectedIds.length === 0" type="warning" @click="thresholdVisible = true">批量修改阈值</el-button>
        </div>
      </div>

      <el-table :data="sensors" v-loading="loading" @selection-change="handleSelectionChange">
        <el-table-column type="selection" width="48" />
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
        <el-table-column prop="last_value_time" label="最后上报" width="180">
          <template #default="{ row }">
            {{ formatTime(row.last_value_time) }}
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

    <div class="chart-container sensors-gap">
      <div class="chart-title">网关管理</div>
      <div class="gateway-list">
        <div v-for="gateway in gateways" :key="gateway.id" class="gateway-item">
          <div>
            <div class="gateway-item__name">{{ gateway.name }}</div>
            <div class="gateway-item__meta">
              {{ gateway.device_type }} / {{ gateway.protocol_type }} / {{ gateway.ip || '-' }} / 最后活跃 {{ formatTime(gateway.last_seen) }}
            </div>
            <div class="gateway-item__meta">
              最近轮询 {{ formatTime(gateway.last_poll_at) }} / {{ gateway.last_poll_status || '未轮询' }} / {{ gateway.last_poll_message || '-' }}
            </div>
          </div>
          <div class="gateway-item__actions">
            <el-tag :type="gateway.status === 'online' ? 'success' : 'warning'">{{ gateway.status === 'online' ? '在线' : '离线' }}</el-tag>
            <el-button size="small" @click="testGatewayConnection(gateway.id)">连通性测试</el-button>
            <el-button size="small" @click="heartbeatGateway(gateway.id)">心跳刷新</el-button>
            <el-button size="small" type="warning" @click="pollGateway(gateway.id)">轮询测试</el-button>
            <el-button size="small" @click="openGatewayDetail(gateway.id)">详情</el-button>
          </div>
        </div>
        <el-empty v-if="gateways.length === 0" description="暂无网关" />
      </div>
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
        <el-form-item label="网关ID">
          <el-input v-model="form.gateway_id" />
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

    <el-dialog v-model="importVisible" title="批量导入传感器" width="720px">
      <el-alert type="info" :closable="false" show-icon title="请输入 JSON 数组，支持名称、类型、阈值和网关ID。" />
      <el-input v-model="importText" type="textarea" :rows="14" class="import-box" />
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" @click="submitImport">导入</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="thresholdVisible" title="批量修改阈值" width="460px">
      <el-form :model="thresholdPatch" label-width="110px">
        <el-form-item label="警告下限">
          <el-input-number v-model="thresholdPatch.warning_low" :precision="1" />
        </el-form-item>
        <el-form-item label="警告上限">
          <el-input-number v-model="thresholdPatch.warning_high" :precision="1" />
        </el-form-item>
        <el-form-item label="严重下限">
          <el-input-number v-model="thresholdPatch.critical_low" :precision="1" />
        </el-form-item>
        <el-form-item label="严重上限">
          <el-input-number v-model="thresholdPatch.critical_high" :precision="1" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="thresholdVisible = false">取消</el-button>
        <el-button type="primary" @click="submitThresholdPatch">应用</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="gatewayVisible" title="新增网关" width="480px">
      <el-form :model="gatewayForm" label-width="100px">
        <el-form-item label="名称">
          <el-input v-model="gatewayForm.name" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="gatewayForm.device_type">
            <el-option label="LoRa" value="lora" />
            <el-option label="NB-IoT" value="nb-iot" />
            <el-option label="Modbus" value="modbus" />
          </el-select>
        </el-form-item>
        <el-form-item label="协议">
          <el-select v-model="gatewayForm.protocol_type">
            <el-option v-for="item in gatewayProtocols" :key="item.key" :label="item.label" :value="item.key" />
          </el-select>
        </el-form-item>
        <el-form-item label="协议示例">
          <el-button @click="applyProtocolTemplate">填充示例</el-button>
        </el-form-item>
        <el-form-item label="IP">
          <el-input v-model="gatewayForm.ip" />
        </el-form-item>
        <el-form-item label="机房">
          <el-input v-model="gatewayForm.room" />
        </el-form-item>
        <el-form-item label="协议配置">
          <el-input v-model="gatewayForm.protocol_config_text" type="textarea" :rows="5" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="gatewayVisible = false">取消</el-button>
        <el-button type="primary" @click="submitGateway">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="gatewayDetailVisible" title="网关详情" width="760px">
      <el-descriptions v-if="selectedGateway" :column="1" border>
        <el-descriptions-item label="名称">{{ selectedGateway.name }}</el-descriptions-item>
        <el-descriptions-item label="协议">{{ selectedGateway.protocol_type }}</el-descriptions-item>
        <el-descriptions-item label="IP">{{ selectedGateway.ip || '-' }}</el-descriptions-item>
        <el-descriptions-item label="最后活跃">{{ formatTime(selectedGateway.last_seen) }}</el-descriptions-item>
        <el-descriptions-item label="最近轮询">{{ formatTime(selectedGateway.last_poll_at) }}</el-descriptions-item>
        <el-descriptions-item label="轮询状态">{{ selectedGateway.last_poll_status || '-' }}</el-descriptions-item>
        <el-descriptions-item label="轮询消息">{{ selectedGateway.last_poll_message || '-' }}</el-descriptions-item>
        <el-descriptions-item label="最近测试">{{ formatTime(selectedGateway.last_connection_test_at) }}</el-descriptions-item>
        <el-descriptions-item label="测试状态">{{ selectedGateway.last_connection_test_status || '-' }}</el-descriptions-item>
        <el-descriptions-item label="测试消息">{{ selectedGateway.last_connection_test_message || '-' }}</el-descriptions-item>
        <el-descriptions-item label="协议配置">
          <pre class="gateway-detail__json">{{ prettyGatewayConfig }}</pre>
        </el-descriptions-item>
      </el-descriptions>

      <div v-if="selectedGateway" class="gateway-detail__summary">
        <div class="gateway-summary-card">
          <div class="gateway-summary-card__label">总事件数</div>
          <div class="gateway-summary-card__value">{{ selectedGateway.poll_event_summary?.total || 0 }}</div>
        </div>
        <div class="gateway-summary-card">
          <div class="gateway-summary-card__label">成功事件</div>
          <div class="gateway-summary-card__value">{{ selectedGateway.poll_event_summary?.success || 0 }}</div>
        </div>
        <div class="gateway-summary-card">
          <div class="gateway-summary-card__label">失败事件</div>
          <div class="gateway-summary-card__value">{{ selectedGateway.poll_event_summary?.error || 0 }}</div>
        </div>
      </div>

      <div v-if="selectedGateway" class="gateway-detail__filters">
        <el-select v-model="gatewayPollFilters.event_type" clearable placeholder="事件类型" @change="reloadGatewayEvents">
          <el-option label="全部事件" value="" />
          <el-option label="轮询" value="poll" />
          <el-option label="连通性测试" value="connection_test" />
        </el-select>
        <el-select v-model="gatewayPollFilters.status" clearable placeholder="状态" @change="reloadGatewayEvents">
          <el-option label="全部状态" value="" />
          <el-option label="成功" value="success" />
          <el-option label="失败" value="error" />
        </el-select>
        <el-date-picker
          v-model="gatewayPollDateRange"
          type="datetimerange"
          range-separator="至"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          value-format="YYYY-MM-DDTHH:mm:ssXXX"
          @change="reloadGatewayEvents"
        />
        <el-button @click="resetGatewayEventFilters">重置</el-button>
      </div>

      <div class="gateway-detail__events">
        <div v-for="event in gatewayPollEvents" :key="`${event.created_at}-${event.event_type}`" class="gateway-detail__event">
          <div class="gateway-detail__event-title">{{ event.event_type }} / {{ event.status }} / {{ formatTime(event.created_at) }}</div>
          <div class="gateway-detail__event-message">{{ event.message || '-' }}</div>
          <pre v-if="event.payload && Object.keys(event.payload).length" class="gateway-detail__payload">{{ JSON.stringify(event.payload, null, 2) }}</pre>
        </div>
        <div v-if="gatewayPollEvents.length === 0" class="gateway-detail__event-message">暂无匹配的轮询事件</div>
      </div>

      <el-pagination
        v-if="selectedGateway"
        class="gateway-detail__pagination"
        layout="prev, pager, next, total"
        :total="gatewayPollTotal"
        :page-size="gatewayPollPageSize"
        :current-page="gatewayPollPage"
        @current-change="handleGatewayEventPageChange"
      />
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDatePicker,
  ElDescriptions,
  ElDescriptionsItem,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElInputNumber,
  ElOption,
  ElPagination,
  ElPopconfirm,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElMessage
} from 'element-plus'
import { gatewayApi } from '@/utils/api'
import { useSensorStore } from '@/stores/sensor'
import { echarts } from '@/utils/echarts'

const sensorStore = useSensorStore()
const loading = computed(() => sensorStore.loading)
const sensors = computed(() => sensorStore.sensors)
const selectedIds = ref([])
const gateways = ref([])
const gatewayProtocols = ref([])

const dialogVisible = ref(false)
const historyVisible = ref(false)
const importVisible = ref(false)
const thresholdVisible = ref(false)
const gatewayVisible = ref(false)
const gatewayDetailVisible = ref(false)
const historyDialogTitle = ref('历史数据')
const isEdit = ref(false)
const editId = ref(null)
const historyChart = ref(null)
let chart = null
const selectedGateway = ref(null)
const gatewayPollEvents = ref([])
const gatewayPollTotal = ref(0)
const gatewayPollPage = ref(1)
const gatewayPollPageSize = ref(8)
const gatewayPollFilters = ref({
  event_type: '',
  status: '',
  time_from: '',
  time_to: ''
})
const gatewayPollDateRange = ref([])

const importText = ref('[\n  {\n    "name": "温度传感器A",\n    "sensor_type": "temperature",\n    "device_serial": "TEMP-01"\n  }\n]')
const gatewayForm = ref({
  name: '',
  device_type: 'lora',
  protocol_type: 'http-json',
  protocol_config_text: '{\n  "register_map": []\n}',
  ip: '',
  room: ''
})
const thresholdPatch = ref({
  warning_low: null,
  warning_high: null,
  critical_low: null,
  critical_high: null
})

const form = ref({
  name: '',
  sensor_type: 'temperature',
  device_serial: '',
  unit: '',
  room: '',
  location: '',
  gateway_id: '',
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
    gateway_id: '',
    warning_low: null,
    warning_high: null,
    critical_low: null,
    critical_high: null
  }
}

function handleSelectionChange(rows) {
  selectedIds.value = rows.map(item => item.id)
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
    gateway_id: sensor.gateway_id || '',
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

async function submitImport() {
  try {
    const items = JSON.parse(importText.value)
    await sensorStore.bulkUpsert(items)
    ElMessage.success('批量导入完成')
    importVisible.value = false
  } catch (error) {
    ElMessage.error(error.message || error.response?.data?.detail || '导入失败')
  }
}

async function submitThresholdPatch() {
  try {
    await sensorStore.bulkUpdateThresholds(selectedIds.value, thresholdPatch.value)
    ElMessage.success('阈值已批量更新')
    thresholdVisible.value = false
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '批量修改失败')
  }
}

async function loadGateways() {
  try {
    gateways.value = await gatewayApi.getAll()
    const protocolPayload = await gatewayApi.getProtocols()
    gatewayProtocols.value = protocolPayload.items || []
  } catch (error) {
    gateways.value = []
  }
}

async function submitGateway() {
  try {
    await gatewayApi.create({
      ...gatewayForm.value,
      protocol_config: JSON.parse(gatewayForm.value.protocol_config_text || '{}')
    })
    ElMessage.success('网关创建成功')
    gatewayVisible.value = false
    gatewayForm.value = { name: '', device_type: 'lora', protocol_type: 'http-json', protocol_config_text: '{\n  "register_map": []\n}', ip: '', room: '' }
    await loadGateways()
  } catch (error) {
    ElMessage.error(error.message || error.response?.data?.detail || '网关创建失败')
  }
}

function applyProtocolTemplate() {
  const descriptor = gatewayProtocols.value.find(item => item.key === gatewayForm.value.protocol_type)
  if (!descriptor?.config_template) {
    return
  }
  gatewayForm.value.protocol_config_text = JSON.stringify(descriptor.config_template, null, 2)
}

async function testGatewayConnection(id) {
  try {
    const result = await gatewayApi.testConnection(id)
    ElMessage.success(result.ok ? `连通性正常：${result.detail}` : `连通性异常：${result.detail}`)
    await loadGateways()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '连通性测试失败')
  }
}

async function heartbeatGateway(id) {
  try {
    await gatewayApi.heartbeat(id)
    ElMessage.success('已更新网关心跳')
    await loadGateways()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '网关心跳失败')
  }
}

async function pollGateway(id) {
  try {
    await gatewayApi.poll(id)
    ElMessage.success('已执行网关轮询')
    await Promise.all([loadGateways(), sensorStore.fetchSensors()])
    if (selectedGateway.value?.id === id) {
      await openGatewayDetail(id)
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '网关轮询失败')
  }
}

async function loadGatewayPollEvents(id) {
  if (gatewayPollDateRange.value?.length === 2) {
    gatewayPollFilters.value.time_from = gatewayPollDateRange.value[0]
    gatewayPollFilters.value.time_to = gatewayPollDateRange.value[1]
  } else {
    gatewayPollFilters.value.time_from = ''
    gatewayPollFilters.value.time_to = ''
  }

  const events = await gatewayApi.getPollEvents(id, {
    page: gatewayPollPage.value,
    page_size: gatewayPollPageSize.value,
    event_type: gatewayPollFilters.value.event_type || undefined,
    status: gatewayPollFilters.value.status || undefined,
    time_from: gatewayPollFilters.value.time_from || undefined,
    time_to: gatewayPollFilters.value.time_to || undefined
  })
  gatewayPollEvents.value = events.items || []
  gatewayPollTotal.value = events.total || 0
  gatewayPollPage.value = events.page || 1
}

async function reloadGatewayEvents() {
  if (!selectedGateway.value?.id) {
    return
  }
  gatewayPollPage.value = 1
  await loadGatewayPollEvents(selectedGateway.value.id)
}

function resetGatewayEventFilters() {
  gatewayPollFilters.value = { event_type: '', status: '', time_from: '', time_to: '' }
  gatewayPollDateRange.value = []
  reloadGatewayEvents()
}

async function handleGatewayEventPageChange(page) {
  gatewayPollPage.value = page
  await loadGatewayPollEvents(selectedGateway.value.id)
}

async function openGatewayDetail(id) {
  try {
    const gateway = await gatewayApi.get(id)
    selectedGateway.value = gateway
    await loadGatewayPollEvents(id)
    gatewayDetailVisible.value = true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '加载网关详情失败')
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

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN')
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

const prettyGatewayConfig = computed(() =>
  selectedGateway.value?.protocol_config ? JSON.stringify(selectedGateway.value.protocol_config, null, 2) : '-'
)

onMounted(() => {
  sensorStore.fetchSensors()
  loadGateways()
})
</script>

<style scoped lang="scss">
.sensors-header {
  gap: 16px;
}

.page-subtitle {
  margin-top: 4px;
  font-size: 13px;
  color: #64748b;
}

.header-actions,
.bulk-toolbar {
  display: flex;
  align-items: center;
}

.header-actions {
  gap: 10px;
}

.bulk-toolbar {
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}

.bulk-toolbar__actions {
  display: flex;
  gap: 10px;
}

.bulk-toolbar__meta {
  font-size: 13px;
  color: #475569;
}

.import-box {
  margin-top: 12px;
}

.sensors-gap {
  margin-top: 16px;
}

.gateway-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.gateway-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fafc;
}

.gateway-item__name {
  font-weight: 600;
  color: #0f172a;
}

.gateway-item__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #64748b;
}

.gateway-item__actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.gateway-detail__json {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-all;
}

.gateway-detail__events {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 16px;
}

.gateway-detail__event {
  padding: 8px 10px;
  border-radius: 8px;
  background: #f8fafc;
}

.gateway-detail__summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 16px;
}

.gateway-summary-card {
  padding: 12px;
  border-radius: 10px;
  background: #f8fafc;
}

.gateway-summary-card__label {
  font-size: 12px;
  color: #64748b;
}

.gateway-summary-card__value {
  margin-top: 6px;
  font-size: 24px;
  font-weight: 700;
  color: #0f172a;
}

.gateway-detail__filters {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 16px;
}

.gateway-detail__event-title {
  font-size: 12px;
  font-weight: 600;
  color: #0f172a;
}

.gateway-detail__event-message {
  margin-top: 4px;
  font-size: 12px;
  color: #64748b;
}

.gateway-detail__payload {
  margin-top: 8px;
  padding: 8px;
  border-radius: 8px;
  background: #e2e8f0;
  font-size: 11px;
  color: #0f172a;
  white-space: pre-wrap;
  word-break: break-all;
}

.gateway-detail__pagination {
  margin-top: 12px;
}
</style>
