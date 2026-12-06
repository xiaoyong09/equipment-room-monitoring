import { defineStore } from 'pinia'
import { ref } from 'vue'
import { annotationApi } from '@/api'
import {
  buildAnnotationProjectPayload,
  buildAnnotationReviewPayload,
  filterAnnotationItems,
  normalizeAnnotationItem
} from '@/utils/annotationWorkspace'

export const useAnnotationStore = defineStore('annotation', () => {
  const loading = ref(false)
  const projects = ref([])
  const items = ref([])
  const currentItem = ref(null)

  async function fetchProjects() {
    loading.value = true
    try {
      projects.value = await annotationApi.getProjects()
      return projects.value
    } finally {
      loading.value = false
    }
  }

  async function fetchItems(filters = {}) {
    loading.value = true
    try {
      const response = await annotationApi.getItems(filters)
      items.value = (response.items || []).map(normalizeAnnotationItem)
      return filterAnnotationItems(items.value, {
        projectId: filters.project_id || filters.projectId || '',
        status: filters.status || ''
      })
    } finally {
      loading.value = false
    }
  }

  async function createProject(draft) {
    loading.value = true
    try {
      const project = await annotationApi.createProject(buildAnnotationProjectPayload(draft))
      projects.value = [
        project,
        ...projects.value.filter(item => item.id !== project.id)
      ]
      return project
    } finally {
      loading.value = false
    }
  }

  async function exportProject(projectId) {
    const selectedProjectId = String(projectId || '').trim()
    if (!selectedProjectId) {
      throw new Error('Select an annotation project before exporting a dataset')
    }

    loading.value = true
    try {
      return await annotationApi.exportProject(selectedProjectId)
    } finally {
      loading.value = false
    }
  }

  async function loadItem(itemId) {
    loading.value = true
    try {
      currentItem.value = normalizeAnnotationItem(await annotationApi.getItem(itemId))
      return currentItem.value
    } finally {
      loading.value = false
    }
  }

  async function saveReview(itemId, review) {
    loading.value = true
    try {
      const payload = buildAnnotationReviewPayload(review)
      const saved = normalizeAnnotationItem(await annotationApi.reviewItem(itemId, payload))
      currentItem.value = saved
      items.value = items.value.map(item => (item.id === itemId ? saved : item))
      return saved
    } finally {
      loading.value = false
    }
  }

  return {
    loading,
    projects,
    items,
    currentItem,
    fetchProjects,
    fetchItems,
    createProject,
    exportProject,
    loadItem,
    saveReview
  }
})
