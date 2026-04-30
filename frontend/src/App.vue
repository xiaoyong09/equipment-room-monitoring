<template>
  <router-view v-if="!showShell" />

  <el-container v-else class="app-container">
    <el-aside :width="isCollapse ? '72px' : '220px'" class="sidebar">
      <div class="logo" @click="$router.push('/')">
        <el-icon><Monitor /></el-icon>
        <span v-if="!isCollapse">设备机房监控</span>
      </div>

      <el-menu :default-active="route.path" class="sidebar-menu" router :collapse="isCollapse">
        <el-menu-item index="/">
          <el-icon><House /></el-icon>
          <span>监控面板</span>
        </el-menu-item>
        <el-menu-item index="/cameras">
          <el-icon><VideoCamera /></el-icon>
          <span>摄像头管理</span>
        </el-menu-item>
        <el-menu-item index="/sensors">
          <el-icon><DataAnalysis /></el-icon>
          <span>传感器管理</span>
        </el-menu-item>
        <el-menu-item index="/alarms">
          <el-icon><Bell /></el-icon>
          <span>报警记录</span>
        </el-menu-item>
        <el-menu-item index="/settings">
          <el-icon><Setting /></el-icon>
          <span>系统设置</span>
        </el-menu-item>
        <el-menu-item index="/health">
          <el-icon><CircleCheck /></el-icon>
          <span>系统健康</span>
        </el-menu-item>
        <el-menu-item index="/watchboard">
          <el-icon><Monitor /></el-icon>
          <span>值守大屏</span>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="header">
        <div class="header-left">
          <el-icon class="collapse-btn" @click="isCollapse = !isCollapse">
            <Fold v-if="!isCollapse" />
            <Expand v-else />
          </el-icon>
          <span class="page-title">{{ route.meta.title || '设备机房监控系统' }}</span>
        </div>

        <div class="header-right">
          <el-badge :value="pendingAlarmCount" :hidden="pendingAlarmCount === 0">
            <el-button circle @click="$router.push('/alarms')">
              <el-icon><Bell /></el-icon>
            </el-button>
          </el-badge>
          <el-dropdown @command="handleCommand">
            <span class="user-info">
              <el-icon><User /></el-icon>
              <span>{{ authStore.username || '管理员' }}</span>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人信息</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="main-content">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElAside,
  ElBadge,
  ElButton,
  ElContainer,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElHeader,
  ElIcon,
  ElMain,
  ElMenu,
  ElMenuItem,
  ElMessage
} from 'element-plus'
import { useAlarmStore } from '@/stores/alarm'
import { useAuthStore } from '@/stores/auth'
import { MONITOR_REALTIME_EVENT } from '@/utils/roiRealtime'

const route = useRoute()
const router = useRouter()
const alarmStore = useAlarmStore()
const authStore = useAuthStore()
const isCollapse = ref(false)
const pendingAlarmCount = computed(() => alarmStore.pendingAlarms.length)
const showShell = computed(() => !authStore.authEnabled || authStore.authenticated)
const realtimeEnabled = computed(() => authStore.initialized && showShell.value)

let ws = null
let shouldReconnect = true

function emitRealtimeMessage(message) {
  window.dispatchEvent(new CustomEvent(MONITOR_REALTIME_EVENT, { detail: message }))
}

function connectWebSocket() {
  if (!showShell.value) {
    return
  }

  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  ws = new WebSocket(`${protocol}//${window.location.host}/ws`)

  ws.onmessage = (event) => {
    const message = JSON.parse(event.data)
    emitRealtimeMessage(message)
    alarmStore.applyRealtimeEvent(message)
  }

  ws.onclose = () => {
    if (shouldReconnect) {
      setTimeout(connectWebSocket, 3000)
    }
  }
}

async function handleCommand(command) {
  if (command === 'logout') {
    await authStore.logout()
    router.push('/login')
    ElMessage.success('已退出登录')
    return
  }

  if (command === 'profile') {
    router.push('/settings')
  }
}

onMounted(() => {
  authStore.initialize().catch(() => null)
})

watch(realtimeEnabled, (visible) => {
  if (!visible) {
    shouldReconnect = false
    if (ws) {
      ws.close()
      ws = null
    }
    return
  }

  shouldReconnect = true
  alarmStore.fetchPendingAlarms()
  if (!ws || ws.readyState === WebSocket.CLOSED) {
    connectWebSocket()
  }
}, { immediate: true })

onUnmounted(() => {
  shouldReconnect = false
  if (ws) {
    ws.close()
  }
})
</script>

<style scoped lang="scss">
.app-container {
  height: 100vh;
}

.sidebar {
  background: linear-gradient(180deg, #1a1a2e 0%, #16213e 100%);
  color: #fff;
  transition: width 0.3s;
}

.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  cursor: pointer;
  font-size: 16px;
  font-weight: 600;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.sidebar-menu {
  border-right: none;
  background: transparent;
}

.sidebar-menu :deep(.el-menu-item) {
  color: rgba(255, 255, 255, 0.72);
}

.sidebar-menu :deep(.el-menu-item:hover),
.sidebar-menu :deep(.el-menu-item.is-active) {
  background: rgba(64, 158, 255, 0.18);
  color: #fff;
}

.header {
  background: #fff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}

.header-left,
.header-right {
  display: flex;
  align-items: center;
  gap: 16px;
}

.collapse-btn {
  cursor: pointer;
  font-size: 20px;
}

.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #303133;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  color: #606266;
}

.main-content {
  background: #f5f7fa;
  padding: 20px;
}

@media (max-width: 900px) {
  .app-container {
    flex-direction: column;
  }

  .sidebar {
    width: 100% !important;
  }

  .header {
    padding: 12px;
    height: auto;
    flex-wrap: wrap;
    gap: 12px;
  }

  .header-left,
  .header-right {
    width: 100%;
    justify-content: space-between;
  }

  .main-content {
    padding: 12px;
  }
}
</style>
