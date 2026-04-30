export function buildHealthRows(readiness = {}) {
  const checks = readiness.checks || {}
  return [
    {
      key: 'model_exists',
      label: '模型文件',
      ok: Boolean(checks.model_exists),
      value: checks.model_path || '-'
    },
    {
      key: 'frontend_build_current',
      label: '前端构建',
      ok: Boolean(checks.frontend_built && checks.frontend_build_current),
      value: checks.frontend_build_current ? '最新' : '需要重新构建'
    },
    {
      key: 'websocket_runtime_supported',
      label: 'WebSocket',
      ok: Boolean(checks.websocket_runtime_supported),
      value: checks.websocket_runtime_provider || '-'
    },
    {
      key: 'auth_enabled',
      label: '认证',
      ok: Boolean(checks.auth_enabled),
      value: checks.auth_enabled ? '已开启' : '未开启'
    },
    {
      key: 'disk_free',
      label: '磁盘空间',
      ok: Number(checks.disk_free_gb || 0) > Number(checks.disk_free_warning_gb || 0),
      value: `${Number(checks.disk_free_gb || 0).toFixed(1)} GB`
    },
    {
      key: 'backup_path_writable',
      label: '备份目录',
      ok: Boolean(checks.backup_path_writable),
      value: checks.backup_path || '-'
    }
  ]
}

export function hasHealthBlockingIssues(readiness = {}) {
  return (readiness.issues || []).length > 0
}
