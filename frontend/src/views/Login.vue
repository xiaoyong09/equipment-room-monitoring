<template>
  <div class="login-page">
    <div class="login-card">
      <div class="login-header">
        <h1>系统登录</h1>
        <p>请输入正式交付版管理员账号</p>
      </div>

      <el-form :model="form" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input v-model="form.username" autocomplete="username" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password autocomplete="current-password" />
        </el-form-item>
        <el-button type="primary" :loading="authStore.loading" class="submit-btn" @click="submit">
          登录
        </el-button>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElButton, ElForm, ElFormItem, ElInput, ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const form = reactive({
  username: 'admin',
  password: ''
})

async function submit() {
  try {
    await authStore.login(form)
    const target = route.query.redirect || '/'
    router.replace(target)
  } catch (error) {
    const message = error.response?.data?.detail || '登录失败'
    ElMessage.error(message)
  }
}
</script>

<style scoped lang="scss">
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background:
    radial-gradient(circle at top, rgba(64, 158, 255, 0.18), transparent 35%),
    linear-gradient(145deg, #0f172a 0%, #111827 45%, #1f2937 100%);
}

.login-card {
  width: min(420px, 100%);
  padding: 32px;
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.96);
  box-shadow: 0 24px 80px rgba(15, 23, 42, 0.24);
}

.login-header {
  margin-bottom: 24px;
}

.login-header h1 {
  margin: 0 0 8px;
  font-size: 30px;
  color: #111827;
}

.login-header p {
  margin: 0;
  color: #6b7280;
}

.submit-btn {
  width: 100%;
  margin-top: 8px;
}
</style>
