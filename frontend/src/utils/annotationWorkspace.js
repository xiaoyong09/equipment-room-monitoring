export const DEFAULT_FIRE_SMOKE_LABELS = Object.freeze(['fire', 'smoke'])

const VISUAL_LABEL_TEXT = {
  fire: '火灾',
  smoke: '烟雾',
  water_leak: '积水',
  intrusion: '人员入侵'
}

const ANNOTATION_STATUS_TEXT = {
  queued: '待复核',
  reviewed: '已复核',
  skipped: '已跳过'
}

const VISUAL_LABEL_ALIASES = {
  fire: 'fire',
  smoke: 'smoke',
  water: 'water_leak',
  water_leak: 'water_leak',
  person: 'intrusion',
  intrusion: 'intrusion'
}

function pad2(value) {
  return String(value).padStart(2, '0')
}

function toDate(value) {
  const date = value instanceof Date ? value : new Date(value)
  return Number.isNaN(date.getTime()) ? new Date() : date
}

function formatDateToken(value) {
  const date = toDate(value)
  return `${date.getFullYear()}${pad2(date.getMonth() + 1)}${pad2(date.getDate())}`
}

function formatTimeToken(value) {
  const date = toDate(value)
  return `${pad2(date.getHours())}${pad2(date.getMinutes())}${pad2(date.getSeconds())}`
}

function normalizeProjectLabels(labels = []) {
  const values = Array.isArray(labels)
    ? labels
    : String(labels || '').split(',')
  const normalized = []

  values.forEach(value => {
    const key = String(value || '').trim().toLowerCase()
    const label = VISUAL_LABEL_ALIASES[key]
    if (label && !normalized.includes(label)) {
      normalized.push(label)
    }
  })

  return normalized
}

function sanitizeFilenameStem(value, fallback = 'camera-fire-smoke') {
  const stem = String(value || '')
    .trim()
    .replace(/[^A-Za-z0-9._-]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return stem || fallback
}

export function getVisualLabelText(label = '') {
  const key = String(label || '').trim()
  return VISUAL_LABEL_TEXT[key] || key || '-'
}

export function getAnnotationStatusText(status = '') {
  const key = String(status || '').trim()
  return ANNOTATION_STATUS_TEXT[key] || key || '-'
}

export function buildDefaultFireSmokeProjectDraft(capturedAt = new Date()) {
  return {
    name: `火灾/烟雾现场样本 ${formatDateToken(capturedAt)}`,
    description: '现场采集的火灾与烟雾验证样本。',
    labels: [...DEFAULT_FIRE_SMOKE_LABELS]
  }
}

export function buildAnnotationProjectPayload(draft = {}) {
  const name = String(draft.name || '').trim()
  if (!name) {
    throw new Error('项目名称不能为空')
  }

  const labels = normalizeProjectLabels(draft.labels)
  if (labels.length === 0) {
    throw new Error('至少选择一个标签')
  }

  return {
    name,
    description: String(draft.description || '').trim(),
    labels
  }
}

export function buildCaptureSamplePayload({
  projectId = '',
  cameraId = '',
  filenamePrefix = '',
  capturedAt = new Date()
} = {}) {
  const selectedProjectId = String(projectId || '').trim()
  if (!selectedProjectId) {
    throw new Error('请先选择标注项目，再采集样本')
  }

  const fallbackStem = sanitizeFilenameStem(`${cameraId || 'camera'}-fire-smoke`)
  const filenameStem = sanitizeFilenameStem(filenamePrefix, fallbackStem)

  return {
    project_id: selectedProjectId,
    filename: `${filenameStem}-${formatDateToken(capturedAt)}-${formatTimeToken(capturedAt)}.jpg`
  }
}

export function buildDatasetExportSummary(result = {}) {
  const exportedCount = Number(result.exported_count ?? result.exportedCount ?? 0) || 0
  const dataYaml = String(result.data_yaml || result.dataYaml || '').trim()
  const datasetRoot = String(result.dataset_root || result.datasetRoot || '').trim()
  const labels = Array.isArray(result.labels) ? result.labels : []

  return {
    message: `已导出 ${exportedCount} 个已复核样本。`,
    detail: dataYaml
      ? `data.yaml：${dataYaml}`
      : `数据集目录：${datasetRoot || '-'}`,
    dataYaml,
    datasetRoot,
    exportedCount,
    labelsText: labels.map(getVisualLabelText).join(', ')
  }
}

export function normalizeAnnotationItem(item = {}) {
  return {
    id: item.id || '',
    projectId: item.project_id || item.projectId || '',
    cameraId: item.camera_id || item.cameraId || '',
    filename: item.filename || '',
    status: item.status || 'queued',
    reviewer: item.reviewer || '',
    imageUrl: `/api/annotations/items/${item.id}/image`,
    boxes: (item.boxes || []).map((box, index) => ({
      id: box.id || `box-${index + 1}`,
      label: box.label || '',
      x: Number(box.x || 0),
      y: Number(box.y || 0),
      width: Number(box.width || 0),
      height: Number(box.height || 0)
    }))
  }
}

export function buildAnnotationReviewPayload({ reviewer = '', status = 'reviewed', boxes = [] } = {}) {
  return {
    reviewer,
    status,
    boxes: boxes.map(box => ({
      label: box.label,
      x: Number(box.x || 0),
      y: Number(box.y || 0),
      width: Number(box.width || 0),
      height: Number(box.height || 0)
    }))
  }
}

export function filterAnnotationItems(items = [], { projectId = '', status = '' } = {}) {
  return items.filter(item => {
    if (projectId && item.projectId !== projectId) {
      return false
    }
    if (status && item.status !== status) {
      return false
    }
    return true
  })
}
