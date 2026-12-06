const PERSPECTIVE_MESSAGE = '仪表透视区域须填写 ROI 内按左上、右上、右下、左下顺序排列的四个角点；不得交叉、重合或超出范围。'

const finiteInput = value => value !== null && value !== undefined && value !== ''
  && typeof value !== 'boolean' && String(value).trim() !== '' && Number.isFinite(Number(value))

export function meterPerspectiveIssue(roi = {}) {
  const points = roi.perspective_points
  if (points == null || (Array.isArray(points) && points.length === 0)) return ''
  if (!Array.isArray(points) || points.length !== 4
    || points.some(point => !finiteInput(point?.x) || !finiteInput(point?.y))) return PERSPECTIVE_MESSAGE
  const values = points.map(point => ({ x: Number(point.x), y: Number(point.y) }))
  const normalized = values.every(point => point.x >= 0 && point.x <= 1 && point.y >= 0 && point.y <= 1)
  const width = normalized ? 1 : Number(roi.width)
  const height = normalized ? 1 : Number(roi.height)
  if (![width, height].every(value => Number.isFinite(value) && value > 0)) return PERSPECTIVE_MESSAGE
  const relative = values.map(point => ({ x: point.x / width, y: point.y / height }))
  if (relative.some(point => point.x < 0 || point.x > 1 || point.y < 0 || point.y > 1)) return PERSPECTIVE_MESSAGE
  for (let index = 0; index < 4; index++) {
    const [a, b, c] = [0, 1, 2].map(step => relative[(index + step) % 4])
    if ((b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x) <= 1e-8) return PERSPECTIVE_MESSAGE
  }
  return ''
}

export function scaleTemplateMeterGeometry(item, box) {
  const sourceWidth = Number(item.width)
  const sourceHeight = Number(item.height)
  const validSize = sourceWidth > 0 && sourceHeight > 0
    && Number.isFinite(sourceWidth) && Number.isFinite(sourceHeight)
  const geometry = {}
  if (finiteInput(item.dial_radius) && Number(item.dial_radius) > 0 && !validSize) geometry.dial_radius = null
  if (finiteInput(item.dial_radius) && Number(item.dial_radius) > 0 && validSize) {
    geometry.dial_radius = Number(item.dial_radius) * Math.min(box.width / sourceWidth, box.height / sourceHeight)
  }
  if (Array.isArray(item.perspective_points) && item.perspective_points.length) {
    const normalized = item.perspective_points.every(point => finiteInput(point?.x) && finiteInput(point?.y)
      && Number(point.x) >= 0 && Number(point.x) <= 1 && Number(point.y) >= 0 && Number(point.y) <= 1)
    geometry.perspective_points = item.perspective_points.map(point => normalized || !validSize ? { ...point }
      : { ...point, x: Number(point.x) / sourceWidth, y: Number(point.y) / sourceHeight })
  }
  return geometry
}
