<template>
  <div class="page-container annotation-workspace">
    <div class="page-header">
      <div>
        <h2 class="page-title">样本标注工作台</h2>
        <div class="page-subtitle">复核待处理视觉样本，并保存矩形标注框。</div>
      </div>
      <div class="annotation-header-actions">
        <el-button type="primary" @click="openProjectDialog">新建火灾/烟雾项目</el-button>
        <el-button :disabled="!selectedProject" :loading="exporting" @click="exportSelectedProject">
          导出数据集
        </el-button>
      </div>
    </div>

    <div class="annotation-toolbar">
      <el-select v-model="filters.projectId" class="annotation-toolbar__select" placeholder="项目" @change="refreshItems">
        <el-option label="全部项目" value="" />
        <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
      </el-select>
      <el-select v-model="filters.status" class="annotation-toolbar__select" placeholder="状态" @change="refreshItems">
        <el-option label="全部状态" value="" />
        <el-option label="待复核" value="queued" />
        <el-option label="已复核" value="reviewed" />
        <el-option label="已跳过" value="skipped" />
      </el-select>
      <el-button @click="refreshItems">刷新</el-button>
    </div>

    <div v-if="lastExportSummary" class="annotation-export-status">
      <div class="annotation-export-status__message">{{ lastExportSummary.message }}</div>
      <div class="annotation-export-status__detail">{{ lastExportSummary.detail }}</div>
      <div v-if="lastExportSummary.labelsText" class="annotation-export-status__detail">
        标签：{{ lastExportSummary.labelsText }}
      </div>
    </div>

    <div class="annotation-layout">
      <section class="annotation-panel annotation-panel--list">
        <div class="annotation-panel__title">样本队列</div>
        <div v-if="filteredItems.length === 0" class="annotation-empty">暂无样本。</div>
        <button
          v-for="item in filteredItems"
          :key="item.id"
          type="button"
          class="annotation-item"
          :class="{ 'annotation-item--active': currentItem?.id === item.id }"
          @click="selectItem(item.id)"
        >
          <div class="annotation-item__name">{{ item.filename || item.id }}</div>
          <div class="annotation-item__meta">{{ getAnnotationStatusText(item.status) }} / {{ item.reviewer || '未分配' }}</div>
        </button>
      </section>

      <section class="annotation-panel annotation-panel--canvas">
        <div class="annotation-panel__title">标注画布</div>
        <div v-if="!currentItem" class="annotation-empty">请选择一个样本进行复核。</div>
        <template v-else>
          <div class="annotation-canvas">
            <img :src="currentItem.imageUrl" alt="标注样本">
            <div
              v-for="box in draftBoxes"
              :key="box.id"
              class="annotation-box"
              :style="boxStyle(box)"
            >
              <span class="annotation-box__label">{{ getVisualLabelText(box.label) || '标签' }}</span>
            </div>
          </div>

          <div class="annotation-boxes">
            <div class="annotation-boxes__header">
              <div>标注框：{{ draftBoxes.length }}</div>
              <el-button type="primary" plain size="small" @click="addBox">新增框</el-button>
            </div>

            <div v-for="(box, index) in draftBoxes" :key="box.id" class="annotation-box-form">
              <el-select v-model="box.label" class="annotation-box-form__label" placeholder="标签">
                <el-option v-for="label in availableLabels" :key="label" :label="getVisualLabelText(label)" :value="label" />
              </el-select>
              <el-input-number v-model="box.x" :min="0" />
              <el-input-number v-model="box.y" :min="0" />
              <el-input-number v-model="box.width" :min="1" />
              <el-input-number v-model="box.height" :min="1" />
              <el-button text type="danger" @click="removeBox(index)">删除</el-button>
            </div>
          </div>

          <div class="annotation-review">
            <el-input v-model="reviewer" placeholder="复核人" />
            <el-select v-model="reviewStatus" placeholder="状态">
              <el-option label="已复核" value="reviewed" />
              <el-option label="已跳过" value="skipped" />
            </el-select>
            <el-button type="primary" :loading="loading" @click="saveReview">保存复核</el-button>
          </div>
        </template>
      </section>
    </div>

    <el-dialog v-model="projectDialogVisible" title="新建火灾/烟雾项目" width="520px">
      <el-form :model="projectDraft" label-width="110px">
        <el-form-item label="名称">
          <el-input v-model="projectDraft.name" placeholder="火灾/烟雾现场样本 20260505" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input
            v-model="projectDraft.description"
            type="textarea"
            :rows="3"
            placeholder="现场采集的火灾与烟雾验证样本。"
          />
        </el-form-item>
        <el-form-item label="标签">
          <el-select v-model="projectDraft.labels" multiple class="annotation-dialog__select">
            <el-option v-for="label in annotationLabelOptions" :key="label" :label="getVisualLabelText(label)" :value="label" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="projectDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="projectSubmitting" @click="submitProject">
          创建项目
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElSelect
} from 'element-plus'
import { useAnnotationStore } from '@/stores/annotation'
import {
  DEFAULT_FIRE_SMOKE_LABELS,
  buildDatasetExportSummary,
  buildDefaultFireSmokeProjectDraft,
  filterAnnotationItems,
  getAnnotationStatusText,
  getVisualLabelText
} from '@/utils/annotationWorkspace'

const route = useRoute()
const annotationStore = useAnnotationStore()

const loading = computed(() => annotationStore.loading)
const projects = computed(() => annotationStore.projects)
const items = computed(() => annotationStore.items)
const currentItem = computed(() => annotationStore.currentItem)

const filters = ref({
  projectId: String(route.query.project_id || route.query.projectId || ''),
  status: ''
})
const reviewer = ref('operator-a')
const reviewStatus = ref('reviewed')
const draftBoxes = ref([])
const projectDialogVisible = ref(false)
const projectSubmitting = ref(false)
const exporting = ref(false)
const projectDraft = ref(buildDefaultFireSmokeProjectDraft())
const lastExportSummary = ref(null)

const annotationLabelOptions = [...DEFAULT_FIRE_SMOKE_LABELS, 'water_leak', 'intrusion']

const filteredItems = computed(() =>
  filterAnnotationItems(items.value, filters.value)
)

const selectedProject = computed(() =>
  projects.value.find(project => project.id === filters.value.projectId)
)

const availableLabels = computed(() => {
  const selectedProject = projects.value.find(project => project.id === filters.value.projectId)
  return selectedProject?.labels?.length
    ? selectedProject.labels
    : ['fire', 'smoke', 'water_leak', 'intrusion']
})

function createEmptyBox() {
  return {
    id: `draft-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
    label: availableLabels.value[0] || '',
    x: 20,
    y: 20,
    width: 120,
    height: 80
  }
}

function boxStyle(box) {
  return {
    left: `${box.x}px`,
    top: `${box.y}px`,
    width: `${box.width}px`,
    height: `${box.height}px`
  }
}

function addBox() {
  draftBoxes.value.push(createEmptyBox())
}

function removeBox(index) {
  draftBoxes.value.splice(index, 1)
}

async function refreshItems() {
  await annotationStore.fetchItems({
    project_id: filters.value.projectId,
    status: filters.value.status
  })
}

function openProjectDialog() {
  projectDraft.value = buildDefaultFireSmokeProjectDraft()
  projectDialogVisible.value = true
}

async function submitProject() {
  projectSubmitting.value = true
  try {
    const project = await annotationStore.createProject(projectDraft.value)
    filters.value.projectId = project.id
    filters.value.status = ''
    projectDialogVisible.value = false
    lastExportSummary.value = null
    await refreshItems()
    ElMessage.success('标注项目已创建')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '创建标注项目失败')
  } finally {
    projectSubmitting.value = false
  }
}

async function exportSelectedProject() {
  exporting.value = true
  try {
    const summary = buildDatasetExportSummary(await annotationStore.exportProject(filters.value.projectId))
    lastExportSummary.value = summary
    ElMessage.success(summary.message)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '导出标注数据集失败')
  } finally {
    exporting.value = false
  }
}

async function selectItem(itemId) {
  const item = await annotationStore.loadItem(itemId)
  draftBoxes.value = item.boxes.length > 0
    ? item.boxes.map(box => ({ ...box }))
    : [createEmptyBox()]
}

async function saveReview() {
  if (!currentItem.value) {
    return
  }

  try {
    const saved = await annotationStore.saveReview(currentItem.value.id, {
      reviewer: reviewer.value,
      status: reviewStatus.value,
      boxes: draftBoxes.value
    })
    draftBoxes.value = saved.boxes.map(box => ({ ...box }))
    await refreshItems()
    ElMessage.success('复核结果已保存')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '保存复核结果失败')
  }
}

onMounted(async () => {
  await annotationStore.fetchProjects()
  await refreshItems()
})
</script>

<style scoped lang="scss">
.annotation-workspace {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-subtitle {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
}

.annotation-header-actions {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.annotation-toolbar,
.annotation-review,
.annotation-boxes__header,
.annotation-box-form {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.annotation-toolbar__select,
.annotation-box-form__label {
  min-width: 180px;
}

.annotation-dialog__select {
  width: 100%;
}

.annotation-export-status {
  padding: 12px 14px;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  background: #eff6ff;
}

.annotation-export-status__message {
  font-size: 13px;
  font-weight: 600;
  color: #1d4ed8;
}

.annotation-export-status__detail {
  margin-top: 4px;
  font-size: 12px;
  color: #334155;
  word-break: break-all;
}

.annotation-layout {
  display: grid;
  grid-template-columns: 280px minmax(0, 1fr);
  gap: 16px;
}

.annotation-panel {
  background: #fff;
  border-radius: 16px;
  padding: 16px;
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
}

.annotation-panel__title {
  font-weight: 600;
  margin-bottom: 12px;
}

.annotation-item {
  width: 100%;
  text-align: left;
  border: 1px solid #dbe4f0;
  background: #f8fafc;
  border-radius: 12px;
  padding: 12px;
  margin-bottom: 10px;
  cursor: pointer;
}

.annotation-item--active {
  border-color: #2563eb;
  background: #eff6ff;
}

.annotation-item__name {
  font-weight: 600;
}

.annotation-item__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #64748b;
}

.annotation-empty {
  color: #64748b;
  padding: 16px 0;
}

.annotation-canvas {
  position: relative;
  display: inline-block;
  max-width: 100%;
  border: 1px solid #dbe4f0;
  border-radius: 12px;
  overflow: hidden;
  background: #0f172a;
}

.annotation-canvas img {
  display: block;
  max-width: 100%;
  height: auto;
}

.annotation-box {
  position: absolute;
  border: 2px solid #22c55e;
  background: rgba(34, 197, 94, 0.08);
  box-sizing: border-box;
}

.annotation-box__label {
  position: absolute;
  top: -22px;
  left: 0;
  background: #16a34a;
  color: #fff;
  font-size: 12px;
  padding: 2px 6px;
  border-radius: 999px;
}

.annotation-boxes {
  margin-top: 16px;
}

.annotation-box-form {
  margin-top: 10px;
}

.annotation-review {
  margin-top: 16px;
}

@media (max-width: 960px) {
  .annotation-layout {
    grid-template-columns: 1fr;
  }
}
</style>
