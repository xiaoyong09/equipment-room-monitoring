<template>
  <router-view v-if="!showShell || isBareRoute" />

  <el-container v-else class="app-container">
    <el-aside :width="isCollapse ? '72px' : '220px'" class="sidebar">
      <div class="logo" @click="$router.push('/')">
        <el-icon><Monitor /></el-icon>
        <span v-if="!isCollapse">设备机房监控</span>
      </div>

      <el-menu
        :default-active="route.path"
        :default-openeds="defaultOpenedMenus"
        class="sidebar-menu"
        router
        :collapse="isCollapse"
      >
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
        <el-menu-item index="/assets">
          <el-icon><DataAnalysis /></el-icon>
          <span>资产台账</span>
        </el-menu-item>
        <el-sub-menu index="/ai-tools">
          <template #title>
            <el-icon><Monitor /></el-icon>
            <span>AI工具</span>
          </template>
          <el-menu-item index="/ai-tools/copilot-workflows">
            <el-icon><DataAnalysis /></el-icon>
            <span>AI Copilot 工作流</span>
          </el-menu-item>
          <el-menu-item index="/ai-tools/model-center">
            <el-icon><DataAnalysis /></el-icon>
            <span>大模型与推理资源</span>
          </el-menu-item>
          <el-menu-item index="/audio-sources">
            <el-icon><DataAnalysis /></el-icon>
            <span>声纹监测</span>
          </el-menu-item>
          <el-menu-item index="/annotations">
            <el-icon><DataAnalysis /></el-icon>
            <span>样本标注工作台</span>
          </el-menu-item>
        </el-sub-menu>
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
  ElSubMenu,
  ElMessage
} from 'element-plus'
import { useAlarmStore } from '@/stores/alarm'
import { useAuthStore } from '@/stores/auth'
import { AUTH_EXPIRED_EVENT } from '@/utils/api'
import { createRealtimeConnectionController } from '@/utils/realtimeConnection'

const route = useRoute()
const router = useRouter()
const alarmStore = useAlarmStore()
const authStore = useAuthStore()
const isCollapse = ref(false)
const authExpiredNotified = ref(false)
const pendingAlarmCount = computed(() => alarmStore.pendingAlarms.length)
const showShell = computed(() => !authStore.authEnabled || authStore.authenticated)
const isBareRoute = computed(() => Boolean(route.meta.standalone || route.meta.public))
const defaultOpenedMenus = computed(() => (
  ['/ai-tools/copilot-workflows', '/ai-tools/model-center', '/audio-sources', '/annotations'].includes(route.path) ? ['/ai-tools'] : []
))
const realtimeEnabled = computed(() => authStore.initialized && showShell.value)

const realtimeConnection = createRealtimeConnectionController({
  onAlarmEvent: (message) => alarmStore.applyRealtimeEvent(message),
  onAuthExpired: (event) => handleAuthExpired({ detail: event })
})

function handleAuthExpired() {
  realtimeConnection.close()
  authStore.markExpired()

  if (!authExpiredNotified.value) {
    authExpiredNotified.value = true
    ElMessage.warning('登录已过期，请重新登录。')
  }

  if (route.path !== '/login') {
    router.replace({
      path: '/login',
      query: { redirect: route.fullPath }
    })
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
  window.addEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired)
  authStore.initialize().catch(() => null)
})

watch(realtimeEnabled, (visible) => {
  if (visible) {
    alarmStore.fetchPendingAlarms()
  }
  realtimeConnection.setEnabled(visible)
}, { immediate: true })

watch(() => authStore.authenticated, (authenticated) => {
  if (authenticated) {
    authExpiredNotified.value = false
  }
})

onUnmounted(() => {
  window.removeEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired)
  realtimeConnection.close()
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

.sidebar-menu :deep(.el-menu) {
  background: transparent;
}

.sidebar-menu :deep(.el-menu-item) {
  color: rgba(255, 255, 255, 0.72);
}

.sidebar-menu :deep(.el-sub-menu__title) {
  color: rgba(255, 255, 255, 0.72);
}

.sidebar-menu :deep(.el-sub-menu .el-menu) {
  background: rgba(8, 15, 35, 0.42);
}

.sidebar-menu :deep(.el-sub-menu .el-menu-item) {
  color: rgba(255, 255, 255, 0.82);
  min-width: 0;
}

.sidebar-menu :deep(.el-menu-item:hover),
.sidebar-menu :deep(.el-menu-item.is-active),
.sidebar-menu :deep(.el-sub-menu__title:hover),
.sidebar-menu :deep(.el-sub-menu.is-active > .el-sub-menu__title) {
  background: rgba(64, 158, 255, 0.18);
  color: #fff;
}

.sidebar-menu :deep(.el-menu--popup) {
  background: #16213e;
  border: 1px solid rgba(255, 255, 255, 0.08);
}

.sidebar-menu :deep(.el-menu--popup .el-menu-item) {
  color: rgba(255, 255, 255, 0.82);
}

.sidebar-menu :deep(.el-menu--popup .el-menu-item:hover),
.sidebar-menu :deep(.el-menu--popup .el-menu-item.is-active) {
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
