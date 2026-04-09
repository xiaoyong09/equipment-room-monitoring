<template>
  <div class="page-container annotation-workspace">
    <div class="page-header">
      <div>
        <h2 class="page-title">Annotation Workspace</h2>
        <div class="page-subtitle">Review queued visual samples and save rectangle labels.</div>
      </div>
    </div>

    <div class="annotation-toolbar">
      <el-select v-model="filters.projectId" class="annotation-toolbar__select" placeholder="Project" @change="refreshItems">
        <el-option label="All Projects" value="" />
        <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
      </el-select>
      <el-select v-model="filters.status" class="annotation-toolbar__select" placeholder="Status" @change="refreshItems">
        <el-option label="All Statuses" value="" />
        <el-option label="Queued" value="queued" />
        <el-option label="Reviewed" value="reviewed" />
        <el-option label="Skipped" value="skipped" />
      </el-select>
      <el-button @click="refreshItems">Refresh</el-button>
    </div>

    <div class="annotation-layout">
      <section class="annotation-panel annotation-panel--list">
        <div class="annotation-panel__title">Queue</div>
        <div v-if="filteredItems.length === 0" class="annotation-empty">No items yet.</div>
        <button
          v-for="item in filteredItems"
          :key="item.id"
          type="button"
          class="annotation-item"
          :class="{ 'annotation-item--active': currentItem?.id === item.id }"
          @click="selectItem(item.id)"
        >
          <div class="annotation-item__name">{{ item.filename || item.id }}</div>
          <div class="annotation-item__meta">{{ item.status }} / {{ item.reviewer || 'unassigned' }}</div>
        </button>
      </section>

      <section class="annotation-panel annotation-panel--canvas">
        <div class="annotation-panel__title">Canvas</div>
        <div v-if="!currentItem" class="annotation-empty">Select an item to review.</div>
        <template v-else>
          <div class="annotation-canvas">
            <img :src="currentItem.imageUrl" alt="annotation item">
            <div
              v-for="box in draftBoxes"
              :key="box.id"
              class="annotation-box"
              :style="boxStyle(box)"
            >
              <span class="annotation-box__label">{{ box.label || 'label' }}</span>
            </div>
          </div>

          <div class="annotation-boxes">
            <div class="annotation-boxes__header">
              <div>Boxes: {{ draftBoxes.length }}</div>
              <el-button type="primary" plain size="small" @click="addBox">Add Box</el-button>
            </div>

            <div v-for="(box, index) in draftBoxes" :key="box.id" class="annotation-box-form">
              <el-select v-model="box.label" class="annotation-box-form__label" placeholder="Label">
                <el-option v-for="label in availableLabels" :key="label" :label="label" :value="label" />
              </el-select>
              <el-input-number v-model="box.x" :min="0" />
              <el-input-number v-model="box.y" :min="0" />
              <el-input-number v-model="box.width" :min="1" />
              <el-input-number v-model="box.height" :min="1" />
              <el-button text type="danger" @click="removeBox(index)">Delete</el-button>
            </div>
          </div>

          <div class="annotation-review">
            <el-input v-model="reviewer" placeholder="Reviewer" />
            <el-select v-model="reviewStatus" placeholder="Status">
              <el-option label="Reviewed" value="reviewed" />
              <el-option label="Skipped" value="skipped" />
            </el-select>
            <el-button type="primary" :loading="loading" @click="saveReview">Save Review</el-button>
          </div>
        </template>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElSelect
} from 'element-plus'
import { useAnnotationStore } from '@/stores/annotation'
import { filterAnnotationItems } from '@/utils/annotationWorkspace'

const annotationStore = useAnnotationStore()

const loading = computed(() => annotationStore.loading)
const projects = computed(() => annotationStore.projects)
const items = computed(() => annotationStore.items)
const currentItem = computed(() => annotationStore.currentItem)

const filters = ref({
  projectId: '',
  status: ''
})
const reviewer = ref('operator-a')
const reviewStatus = ref('reviewed')
const draftBoxes = ref([])

const filteredItems = computed(() =>
  filterAnnotationItems(items.value, filters.value)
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
    ElMessage.success('Review saved')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || 'Failed to save review')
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
