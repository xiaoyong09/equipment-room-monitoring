<template>
  <div class="page-container">
    <div class="page-header cameras-header">
      <div>
        <h2 class="page-title">摄像头管理</h2>
        <div class="page-subtitle">支持批量启停分析、批量导入设备与跳转 ROI 调试</div>
      </div>
      <div class="header-actions">
        <el-button @click="importVisible = true">批量导入</el-button>
        <el-button type="primary" @click="showAddDialog">
          <el-icon><Plus /></el-icon>
          添加摄像头
        </el-button>
      </div>
    </div>

    <div class="table-container">
      <div class="bulk-toolbar">
        <div class="bulk-toolbar__meta">已选择 {{ selectedIds.length }} 台摄像头</div>
        <div class="bulk-toolbar__actions">
          <el-button :disabled="selectedIds.length === 0" type="success" @click="bulkStart">批量启动分析</el-button>
          <el-button :disabled="selectedIds.length === 0" type="warning" @click="bulkStop">批量停止分析</el-button>
        </div>
      </div>

      <el-table :data="cameras" v-loading="loading" @selection-change="handleSelectionChange">
        <el-table-column type="selection" width="48" />
        <el-table-column prop="name" label="名称" min-width="160">
          <template #default="{ row }">
            <el-button link type="primary" @click="$router.push(`/cameras/${row.id}`)">
              {{ row.name }}
            </el-button>
          </template>
        </el-table-column>
        <el-table-column prop="ip" label="IP地址" width="150" />
        <el-table-column prop="camera_type" label="类型" width="120">
          <template #default="{ row }">
            {{ getCameraTypeText(row.camera_type) }}
          </template>
        </el-table-column>
        <el-table-column prop="room" label="机房" width="120" />
        <el-table-column prop="location" label="位置" min-width="160" />
        <el-table-column prop="status" label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="getStatusTag(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="300" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.status !== 'analyzing'"
              type="success"
              size="small"
              @click="startAnalysis(row.id)"
            >
              启动分析
            </el-button>
            <el-button
              v-else
              type="warning"
              size="small"
              @click="stopAnalysis(row.id)"
            >
              停止分析
            </el-button>
            <el-button size="small" @click="$router.push(`/cameras/${row.id}`)">ROI调试</el-button>
            <el-button size="small" @click="editCamera(row)">编辑</el-button>
            <el-popconfirm title="确定删除该摄像头？" @confirm="deleteCamera(row.id)">
              <template #reference>
                <el-button type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="dialogVisible" :title="isEdit ? '编辑摄像头' : '添加摄像头'" width="520px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="请输入摄像头名称" />
        </el-form-item>
        <el-form-item label="IP地址" required>
          <el-input v-model="form.ip" placeholder="请输入IP地址" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.camera_type" placeholder="请选择">
            <el-option label="海康威视" value="hikvision" />
            <el-option label="萤石" value="ezviz" />
            <el-option label="大华" value="dahua" />
            <el-option label="宇视" value="uniview" />
          </el-select>
        </el-form-item>
        <el-form-item label="用户名">
          <el-input v-model="form.username" placeholder="默认 admin" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password />
        </el-form-item>
        <el-form-item label="机房">
          <el-input v-model="form.room" />
        </el-form-item>
        <el-form-item label="位置">
          <el-input v-model="form.location" />
        </el-form-item>
        <el-form-item label="RTSP地址">
          <el-input v-model="form.rtsp_url" placeholder="可选，留空时自动生成" />
        </el-form-item>
        <el-form-item label="璇嗗埆绫诲瀷">
          <el-select v-model="form.config.detect_types" multiple collapse-tags collapse-tags-tooltip>
            <el-option
              v-for="item in detectionOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitForm">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importVisible" title="批量导入摄像头" width="720px">
      <el-alert type="info" :closable="false" show-icon title="请输入 JSON 数组，每项至少包含 name 和 ip。" />
      <el-input v-model="importText" type="textarea" :rows="14" class="import-box" />
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" @click="submitImport">导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElMessage,
  ElOption,
  ElPopconfirm,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { useCameraStore } from '@/stores/camera'

const cameraStore = useCameraStore()

const loading = computed(() => cameraStore.loading)
const cameras = computed(() => cameraStore.cameras)
const selectedIds = ref([])

const dialogVisible = ref(false)
const importVisible = ref(false)
const isEdit = ref(false)
const editId = ref(null)
const importText = ref('[\n  {\n    "name": "机房摄像头1",\n    "ip": "192.168.1.10",\n    "camera_type": "hikvision"\n  }\n]')

const detectionOptions = [
  { label: '鐏剦', value: 'fire' },
  { label: '鐑熼浘', value: 'smoke' },
  { label: '婕忔按', value: 'water_leak' },
  { label: '鍏ヤ镜', value: 'intrusion' }
]

const form = ref({
  name: '',
  ip: '',
  camera_type: 'hikvision',
  username: 'admin',
  password: '',
  room: '',
  location: '',
  rtsp_url: '',
  config: {
    detect_types: detectionOptions.map(item => item.value)
  }
})

function resetForm() {
  form.value = {
    name: '',
    ip: '',
    camera_type: 'hikvision',
    username: 'admin',
    password: '',
    room: '',
    location: '',
    rtsp_url: '',
    config: {
      detect_types: detectionOptions.map(item => item.value)
    }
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

function editCamera(camera) {
  isEdit.value = true
  editId.value = camera.id
  form.value = {
    name: camera.name,
    ip: camera.ip,
    camera_type: camera.camera_type,
    username: camera.username || 'admin',
    password: '',
    room: camera.room || '',
    location: camera.location || '',
    rtsp_url: camera.rtsp_url || '',
    config: {
      detect_types: Array.isArray(camera.config?.detect_types) && camera.config.detect_types.length > 0
        ? [...camera.config.detect_types]
        : detectionOptions.map(item => item.value)
    }
  }
  dialogVisible.value = true
}

async function submitForm() {
  if (!form.value.name || !form.value.ip) {
    ElMessage.warning('请填写名称和 IP 地址')
    return
  }

  try {
    const payload = {
      ...form.value,
      config: {
        ...(form.value.config || {}),
        detect_types: [...(form.value.config?.detect_types || detectionOptions.map(item => item.value))]
      }
    }
    if (isEdit.value) {
      await cameraStore.updateCamera(editId.value, payload)
      ElMessage.success('更新成功')
    } else {
      await cameraStore.createCamera(payload)
      ElMessage.success('添加成功')
    }
    dialogVisible.value = false
    await cameraStore.fetchCameras()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

async function submitImport() {
  try {
    const items = JSON.parse(importText.value)
    await cameraStore.bulkUpsert(items)
    ElMessage.success('批量导入完成')
    importVisible.value = false
  } catch (error) {
    ElMessage.error(error.message || error.response?.data?.detail || '导入失败')
  }
}

async function deleteCamera(id) {
  try {
    await cameraStore.deleteCamera(id)
    ElMessage.success('删除成功')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除失败')
  }
}

async function startAnalysis(id) {
  try {
    await cameraStore.startAnalysis(id)
    ElMessage.success('已启动分析')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动失败')
    await cameraStore.fetchCameras()
  }
}

async function stopAnalysis(id) {
  try {
    await cameraStore.stopAnalysis(id)
    ElMessage.success('已停止分析')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '停止失败')
  }
}

async function bulkStart() {
  try {
    const result = await cameraStore.bulkStartAnalysis(selectedIds.value)
    ElMessage.success(`已批量启动 ${result.started} 台摄像头`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '批量启动失败')
  }
}

async function bulkStop() {
  try {
    const result = await cameraStore.bulkStopAnalysis(selectedIds.value)
    ElMessage.success(`已批量停止 ${result.stopped} 台摄像头`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '批量停止失败')
  }
}

function getCameraTypeText(type) {
  const map = { hikvision: '海康威视', ezviz: '萤石', dahua: '大华', uniview: '宇视' }
  return map[type] || type
}

function getStatusTag(status) {
  const map = { online: 'success', offline: 'info', analyzing: 'warning', error: 'danger' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { online: '在线', offline: '离线', analyzing: '分析中', error: '异常' }
  return map[status] || status
}

onMounted(() => {
  cameraStore.fetchCameras()
})
</script>

<style scoped lang="scss">
.cameras-header {
  gap: 16px;
}

.page-subtitle {
  margin-top: 4px;
  font-size: 13px;
  color: #64748b;
}

.header-actions,
.bulk-toolbar,
.bulk-toolbar__actions {
  display: flex;
  align-items: center;
}

.header-actions,
.bulk-toolbar__actions {
  gap: 10px;
}

.bulk-toolbar {
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}

.bulk-toolbar__meta {
  font-size: 13px;
  color: #475569;
}

.import-box {
  margin-top: 12px;
}
</style>
