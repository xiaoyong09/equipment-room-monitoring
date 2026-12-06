const clone = value => JSON.parse(JSON.stringify(value))

export function digitalDisplayName(field = {}, index = 0) {
  return ['name', 'field_name', 'id', 'key', 'label'].map(key => String(field[key] || '').trim()).find(Boolean) || `field_${index + 1}`
}

export function preserveMeterAdvancedConfig(roi = {}) {
  return {
    sub_displays: Array.isArray(roi.sub_displays) ? clone(roi.sub_displays) : [],
    digital_meter_template_id: String(roi.digital_meter_template_id || ''),
    field_text_only: Boolean(roi.field_text_only),
    ocr_command: clone(roi.ocr_command || ''),
    ocr_timeout_seconds: Number(roi.ocr_timeout_seconds ?? 8)
  }
}

export function digitalMeterFieldsIssue(roi = {}) {
  const fields = roi.sub_displays
  if (fields == null || (Array.isArray(fields) && fields.length === 0)) return ''
  if (!Array.isArray(fields) || fields.length > 32) return '数字仪表显示区必须为列表，最多 32 个'
  const names = new Set()
  let primaries = 0
  for (const [index, field] of fields.entries()) {
    if (!field || typeof field !== 'object' || Array.isArray(field)) return '数字仪表显示区必须为对象'
    if (['is_primary', 'field_text_only'].some(key => key in field && typeof field[key] !== 'boolean')) return '主读数与文字显示标记必须使用布尔值'
    const name = digitalDisplayName(field, index)
    if (names.has(name)) return '数字仪表显示区名称必须唯一'
    names.add(name)
    const values = ['x', 'y', 'width', 'height'].map((key, i) => field[key] === undefined ? (i < 2 ? 0 : 1) : field[key])
    if (values.some(value => value == null || typeof value === 'boolean' || String(value).trim() === '' || !Number.isFinite(Number(value)))) return '数字仪表显示区须使用 ROI 内 0—1 的有效相对范围，不得越界'
    const [x, y, width, height] = values.map(Number)
    if (Math.min(x, y) < 0 || Math.min(width, height) <= 0 || x + width > 1 + 1e-8 || y + height > 1 + 1e-8) return '数字仪表显示区须使用 ROI 内 0—1 的有效相对范围，不得越界'
    if (field.is_primary) {
      primaries++
      if (field.field_text_only) return '文字显示区不能作为数值主读数'
    }
  }
  return primaries > 1 ? '数字仪表最多指定一个数值主读数' : ''
}
