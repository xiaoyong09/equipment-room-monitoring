<template>
  <div class="setup-page">
    <div class="setup-panel">
      <h1>首次启动向导</h1>
      <div class="setup-status">{{ wizard.needs_setup ? '需要完成初始化' : '初始化已完成' }}</div>

      <el-form label-width="120px" class="setup-form">
        <el-form-item label="管理员账号">
          <el-input v-model="form.username" placeholder="admin" />
        </el-form-item>
        <el-form-item label="管理员密码">
          <el-input v-model="form.password" type="password" show-password placeholder="至少 8 位" />
        </el-form-item>
        <el-form-item label="信任主机">
          <el-select v-model="form.trusted_hosts" multiple filterable allow-create default-first-option placeholder="127.0.0.1">
            <el-option label="127.0.0.1" value="127.0.0.1" />
            <el-option label="localhost" value="localhost" />
          </el-select>
        </el-form-item>
        <el-form-item label="允许来源">
          <el-select v-model="form.cors_allowed_origins" multiple filterable allow-create default-first-option placeholder="http://127.0.0.1:8000">
            <el-option label="http://127.0.0.1:8000" value="http://127.0.0.1:8000" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="completeWizard">完成初始化</el-button>
          <el-button @click="loadWizard">刷新状态</el-button>
        </el-form-item>
      </el-form>

      <div class="setup-checks">
        <div v-for="row in healthRows" :key="row.key" class="setup-check">
          <span>{{ row.label }}</span>
          <el-tag :type="row.ok ? 'success' : 'danger'" size="small">{{ row.ok ? 'OK' : 'FAIL' }}</el-tag>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElButton, ElForm, ElFormItem, ElInput, ElMessage, ElOption, ElSelect, ElTag } from 'element-plus'
import { systemApi } from '@/utils/api'
import { buildHealthRows } from '@/utils/systemHealth'

const router = useRouter()
const saving = ref(false)
const wizard = ref({ needs_setup: true, readiness: { checks: {}, issues: [] } })
const form = ref({
  username: 'admin',
  password: '',
  trusted_hosts: ['127.0.0.1', 'localhost'],
  cors_allowed_origins: []
})
const healthRows = computed(() => buildHealthRows(wizard.value.readiness || {}))

async function loadWizard() {
  wizard.value = await systemApi.getStartupWizard()
}

async function completeWizard() {
  if (!form.value.password || form.value.password.length < 8) {
    ElMessage.error('管理员密码至少 8 位')
    return
  }
  saving.value = true
  try {
    wizard.value = await systemApi.completeStartupWizard(form.value)
    ElMessage.success('初始化已完成')
    router.push('/login')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '初始化失败')
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  loadWizard().catch(() => ElMessage.error('加载启动向导失败'))
})
</script>

<style scoped lang="scss">
.setup-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: #f1f5f9;
}

.setup-panel {
  width: min(720px, 100%);
  padding: 28px;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.08);
}

.setup-panel h1 {
  margin: 0 0 8px;
  font-size: 26px;
  color: #0f172a;
}

.setup-status {
  margin-bottom: 20px;
  color: #64748b;
}

.setup-form {
  margin-bottom: 16px;
}

.setup-checks {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px;
}

.setup-check {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
}
</style>
