import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/login',
    name: 'Login',
    meta: { title: '登录', public: true },
    component: () => import('@/views/Login.vue')
  },
  {
    path: '/',
    name: 'Dashboard',
    meta: { title: '监控面板' },
    component: () => import('@/views/Dashboard.vue')
  },
  {
    path: '/cameras',
    name: 'Cameras',
    meta: { title: '摄像头管理' },
    component: () => import('@/views/Cameras.vue')
  },
  {
    path: '/cameras/:id',
    name: 'CameraDetail',
    meta: { title: '摄像头详情' },
    component: () => import('@/views/CameraDetail.vue')
  },
  {
    path: '/sensors',
    name: 'Sensors',
    meta: { title: '传感器管理' },
    component: () => import('@/views/Sensors.vue')
  },
  {
    path: '/alarms',
    name: 'Alarms',
    meta: { title: '报警记录' },
    component: () => import('@/views/Alarms.vue')
  },
  {
    path: '/settings',
    name: 'Settings',
    meta: { title: '系统设置' },
    component: () => import('@/views/Settings.vue')
  },
  {
    path: '/health',
    name: 'SystemHealth',
    meta: { title: '系统健康' },
    component: () => import('@/views/SystemHealth.vue')
  },
  {
    path: '/setup',
    name: 'StartupWizard',
    meta: { title: '首次启动向导', public: true },
    component: () => import('@/views/StartupWizard.vue')
  },
  {
    path: '/watchboard',
    name: 'Watchboard',
    meta: { title: '值守大屏' },
    component: () => import('@/views/Watchboard.vue')
  },
  {
    path: '/annotations',
    name: 'AnnotationWorkspace',
    meta: { title: '鏍囨敞宸ヤ綔鍙?' },
    component: () => import('@/views/AnnotationWorkspace.vue')
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
