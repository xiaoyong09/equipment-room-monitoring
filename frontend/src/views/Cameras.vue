<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">摄像头管理</h2>
      <el-button type="primary" @click="showAddDialog">
        <el-icon><Plus /></el-icon>
        添加摄像头
      </el-button>
    </div>

    <div class="table-container">
      <el-table :data="cameras" v-loading="loading">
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
        <el-table-column label="操作" width="280" fixed="right">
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
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitForm">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElOption,
  ElPopconfirm,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElMessage
} from 'element-plus'
import { useCameraStore } from '@/stores/camera'

const cameraStore = useCameraStore()

const loading = computed(() => cameraStore.loading)
const cameras = computed(() => cameraStore.cameras)

const dialogVisible = ref(false)
const isEdit = ref(false)
const editId = ref(null)

const form = ref({
  name: '',
  ip: '',
  camera_type: 'hikvision',
  username: 'admin',
  password: '',
  room: '',
  location: '',
  rtsp_url: ''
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
    rtsp_url: ''
  }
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
    rtsp_url: camera.rtsp_url || ''
  }
  dialogVisible.value = true
}

async function submitForm() {
  if (!form.value.name || !form.value.ip) {
    ElMessage.warning('请填写名称和 IP 地址')
    return
  }

  try {
    if (isEdit.value) {
      await cameraStore.updateCamera(editId.value, form.value)
      ElMessage.success('更新成功')
    } else {
      await cameraStore.createCamera(form.value)
      ElMessage.success('添加成功')
    }
    dialogVisible.value = false
    await cameraStore.fetchCameras()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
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
