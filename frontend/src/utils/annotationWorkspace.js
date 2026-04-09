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
