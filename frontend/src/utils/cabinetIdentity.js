export function normalizeCabinetIdentity(value = {}) {
  const identity = value && typeof value === 'object' ? value : {}
  return Object.fromEntries([
    'manufacturer', 'model', 'layout_version', 'template_version', 'project_scope', 'room_type'
  ].map(key => [key, String(identity[key] || (key === 'template_version' ? '1.0' : '')).trim()]))
}

export function formatCabinetTemplateLabel(template = {}) {
  const identity = normalizeCabinetIdentity(template.cabinet_identity)
  const description = [identity.manufacturer, identity.model, identity.layout_version].filter(Boolean).join(' / ')
  return `${template.name || template.id || '柜型模板'}${description ? ` · ${description}` : ''} · v${identity.template_version}`
}

export function filterCabinetTemplates(templates = [], query = '') {
  const words = String(query || '').toLocaleLowerCase().trim().split(/\s+/).filter(Boolean)
  return templates.filter(template => {
    const haystack = [template.name, template.template_category,
      ...Object.values(normalizeCabinetIdentity(template.cabinet_identity))].join(' ').toLocaleLowerCase()
    return words.every(word => haystack.includes(word))
  })
}

export function buildCabinetTemplateBinding(template = {}, rois = [], appliedAt = new Date().toISOString()) {
  return {
    template_id: String(template.id || template.template_key || ''),
    template_name: String(template.name || template.id || ''),
    cabinet_identity: normalizeCabinetIdentity(template.cabinet_identity),
    applied_at: appliedAt,
    source_updated_at: String(template.updated_at || template.created_at || ''),
    point_refs: rois.map(roi => ({ roi_kind: roi.roi_type, roi_id: roi.id }))
  }
}

export function pruneCabinetTemplateBindings(bindings = [], collections = {}) {
  const points = new Set(Object.entries(collections).flatMap(([kind, items]) => items.map(item => `${kind}:${item.id}`)))
  return bindings.map(binding => ({
    ...binding,
    point_refs: binding.point_refs.filter(ref => points.has(`${ref.roi_kind}:${ref.roi_id}`))
  })).filter(binding => binding.point_refs.length > 0)
}
