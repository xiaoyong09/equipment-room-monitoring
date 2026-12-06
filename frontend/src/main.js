import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElLoadingDirective,
  provideGlobalConfig
} from 'element-plus'
import {
  Back,
  Bell,
  CircleCheck,
  DataAnalysis,
  Expand,
  Fold,
  House,
  Monitor,
  Plus,
  Setting,
  User,
  VideoCamera
} from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import zhCn from 'element-plus/dist/locale/zh-cn.mjs'
import App from './App.vue'
import router from './router'
import { useAuthStore } from '@/stores/auth'
import './styles/main.scss'

const pinia = createPinia()
const app = createApp(App)

const iconComponents = {
  Back,
  Bell,
  CircleCheck,
  DataAnalysis,
  Expand,
  Fold,
  House,
  Monitor,
  Plus,
  Setting,
  User,
  VideoCamera
}

for (const [name, component] of Object.entries(iconComponents)) {
  app.component(name, component)
}

app.directive('loading', ElLoadingDirective)
provideGlobalConfig({ locale: zhCn }, app, true)

router.beforeEach(async (to) => {
  const authStore = useAuthStore(pinia)
  try {
    await authStore.initialize()
  } catch {
    // Keep the app navigable when the auth probe fails so local debugging
    // does not degrade into a blank screen.
    if (!to.meta.public) {
      return { name: 'Login', query: { redirect: to.fullPath } }
    }
    return true
  }

  if (authStore.authEnabled && !authStore.authenticated && !to.meta.public) {
    return { name: 'Login', query: { redirect: to.fullPath } }
  }

  if (authStore.authEnabled && authStore.authenticated && to.name === 'Login') {
    return to.query.redirect || '/'
  }

  return true
})

app.use(pinia)
app.use(router)

app.mount('#app')
