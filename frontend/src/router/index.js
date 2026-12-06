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
    path: '/cameras/:id/roi-recognition-preview',
    name: 'ExternalRoiRecognitionPreview',
    meta: { title: '外部 ROI 识别预览' },
    component: () => import('@/views/ExternalRoiRecognitionPreview.vue')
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
    path: '/assets',
    name: 'AssetLedger',
    meta: { title: '资产台账' },
    component: () => import('@/views/AssetLedger.vue')
  },
  {
    path: '/audio-sources',
    name: 'AudioSources',
    meta: { title: '声纹监测' },
    component: () => import('@/views/AudioSources.vue')
  },
  {
    path: '/ai-tools/copilot-workflows',
    name: 'CopilotWorkflows',
    meta: { title: 'AI Copilot 工作流' },
    component: () => import('@/views/CopilotWorkflows.vue')
  },
  {
    path: '/ai-tools/model-center',
    name: 'AIModelCenter',
    meta: { title: '大模型与推理资源' },
    component: () => import('@/views/AIModelCenter.vue')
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
    meta: { title: '值守大屏', standalone: true },
    component: () => import('@/views/Watchboard.vue')
  },
  {
    path: '/annotations',
    name: 'AnnotationWorkspace',
    meta: { title: '样本标注工作台' },
    component: () => import('@/views/AnnotationWorkspace.vue')
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
