<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">系统设置</h2>
    </div>

    <div class="chart-container">
      <el-form :model="config" label-width="150px" v-loading="loading">
        <el-divider content-position="left">服务器配置</el-divider>
        <el-form-item label="监听地址">
          <el-input v-model="config.host" placeholder="0.0.0.0" />
        </el-form-item>
        <el-form-item label="监听端口">
          <el-input-number v-model="config.port" :min="1" :max="65535" />
        </el-form-item>
        <el-form-item label="调试模式">
          <el-switch v-model="config.debug" />
        </el-form-item>

        <el-divider content-position="left">AI 配置</el-divider>
        <el-form-item label="模型路径">
          <el-input v-model="config.model_path" placeholder="./assets/models/yolov8n.pt" />
        </el-form-item>
        <el-form-item label="使用 GPU">
          <el-switch v-model="config.use_gpu" />
        </el-form-item>
        <el-form-item label="默认分析间隔(秒)">
          <el-input-number v-model="config.analyze_interval" :min="1" :max="60" :precision="1" />
        </el-form-item>

        <el-divider content-position="left">报警配置</el-divider>
        <el-form-item label="启用语音">
          <el-switch v-model="config.enable_voice" />
        </el-form-item>
        <el-form-item label="启用推送">
          <el-switch v-model="config.enable_push" />
        </el-form-item>
        <el-form-item label="报警冷却(秒)">
          <el-input-number v-model="config.alarm_cooldown" :min="0" :max="3600" />
        </el-form-item>

        <el-divider content-position="left">语音配置</el-divider>
        <el-form-item label="音量">
          <el-slider v-model="config.voice_volume" :min="0" :max="1" :step="0.1" />
        </el-form-item>
        <el-form-item>
          <el-button @click="testVoice">测试语音</el-button>
        </el-form-item>

        <el-divider content-position="left">日志配置</el-divider>
        <el-form-item label="日志级别">
          <el-select v-model="config.log_level">
            <el-option label="DEBUG" value="DEBUG" />
            <el-option label="INFO" value="INFO" />
            <el-option label="WARNING" value="WARNING" />
            <el-option label="ERROR" value="ERROR" />
          </el-select>
        </el-form-item>
        <el-form-item label="日志路径">
          <el-input v-model="config.log_path" placeholder="./logs" />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" @click="saveConfig">保存配置</el-button>
          <el-button @click="loadConfig">重载</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElDivider,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElOption,
  ElSelect,
  ElSlider,
  ElSwitch,
  ElMessage
} from 'element-plus'
import { systemApi, voiceApi } from '@/utils/api'

const loading = ref(false)
const config = ref({
  host: '0.0.0.0',
  port: 8000,
  debug: false,
  db_path: './data/monitor.db',
  model_path: './assets/models/yolov8n.pt',
  use_gpu: false,
  analyze_interval: 5.0,
  enable_voice: false,
  enable_push: false,
  alarm_cooldown: 60,
  voice_volume: 0.8,
  log_level: 'INFO',
  log_path: './logs'
})

async function loadConfig() {
  loading.value = true
  try {
    const data = await systemApi.getConfig()
    config.value = { ...config.value, ...data }
  } catch (error) {
    ElMessage.error('加载配置失败')
  } finally {
    loading.value = false
  }
}

async function saveConfig() {
  loading.value = true
  try {
    await systemApi.updateConfig(config.value)
    ElMessage.success('配置保存成功')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存配置失败')
  } finally {
    loading.value = false
  }
}

async function testVoice() {
  try {
    await voiceApi.test()
    ElMessage.success('语音测试已发送')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '语音测试失败')
  }
}

onMounted(() => {
  loadConfig()
})
</script>
