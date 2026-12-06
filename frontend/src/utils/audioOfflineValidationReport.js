const SEVERITY_TEXT = {
  normal: '正常',
  warning: '预警',
  critical: '严重',
}

function normalizeText(value, fallback = '-') {
  const text = String(value ?? '').trim()
  return text || fallback
}

function normalizeFiles(files) {
  return Array.isArray(files)
    ? files.map(item => String(item || '').trim()).filter(Boolean)
    : []
}

function normalizeScoreResult(result = {}, fallbackFilePath = '') {
  const severity = normalizeText(result.severity, 'unknown')
  const alarmCreated = Boolean(result.alarm_created)
  return {
    file_path: normalizeText(result.file_path || result.features?.file_path || fallbackFilePath),
    score_method: normalizeText(result.score_method),
    anomaly_score: Number(result.anomaly_score || 0),
    severity,
    severity_text: SEVERITY_TEXT[severity] || severity,
    alarm_created: alarmCreated,
    alarm_text: alarmCreated ? '已触发' : '未触发',
  }
}

export function buildAudioOfflineValidationReport({
  source = {},
  normalFiles = [],
  abnormalFile = '',
  thresholdSigma = 3,
  normalScoreResults = [],
  scoreResult = {},
  checkedAt = new Date().toISOString(),
} = {}) {
  const normalizedNormalScoreResults = Array.isArray(normalScoreResults)
    ? normalScoreResults.map(result => normalizeScoreResult(result)).filter(result => result.file_path !== '-')
    : []
  const abnormalScoreResult = normalizeScoreResult(scoreResult, abnormalFile)
  const normalCheckStatus = normalizedNormalScoreResults.length === 0
    ? 'not_checked'
    : normalizedNormalScoreResults.every(result => result.severity === 'normal' && !result.alarm_created)
      ? 'pass'
      : 'manual_review'
  const abnormalDetected = abnormalScoreResult.severity === 'warning' || abnormalScoreResult.severity === 'critical'
  return {
    report_name: '声纹离线样本验证报告',
    checked_at: normalizeText(checkedAt),
    source_id: normalizeText(source.id),
    source_name: normalizeText(source.name),
    room: normalizeText(source.room),
    location: normalizeText(source.location),
    normal_files: normalizeFiles(normalFiles),
    abnormal_file: normalizeText(abnormalFile),
    threshold_sigma: Number(thresholdSigma || 3),
    normal_score_results: normalizedNormalScoreResults,
    normal_check_status: normalCheckStatus,
    score_result: abnormalScoreResult,
    overall_status: normalCheckStatus === 'pass' && abnormalDetected ? 'pass' : 'manual_review',
  }
}

export function renderAudioOfflineValidationReportMarkdown(report) {
  const normalRows = (report.normal_files || [])
    .map((file, index) => `| ${index + 1} | ${file} |`)
    .join('\n') || '| - | - |'
  const normalResultRows = (report.normal_score_results || [])
    .map((result, index) => `| ${index + 1} | ${result.file_path} | ${result.anomaly_score.toFixed(2)} | ${result.severity_text} | ${result.alarm_text} |`)
    .join('\n') || '| - | - | - | - | - |'
  const normalCheckText = {
    pass: '误报校验通过',
    manual_review: '需要复核',
    not_checked: '未执行',
  }[report.normal_check_status] || report.normal_check_status
  return [
    '# 声纹离线样本验证报告',
    '',
    '## 点位信息',
    '',
    `- 点位名称：${report.source_name}`,
    `- 机房：${report.room}`,
    `- 安装位置：${report.location}`,
    `- 验证时间：${report.checked_at}`,
    '',
    '## 样本信息',
    '',
    '| 序号 | 正常样本路径 |',
    '| --- | --- |',
    normalRows,
    '',
    `- 异常样本路径：${report.abnormal_file}`,
    `- 训练灵敏度：${report.threshold_sigma}`,
    '',
    '## 验证结果',
    '',
    '### 正常样本复测结果',
    '',
    '| 序号 | 样本路径 | 异常分数 | 判断状态 | 是否告警 |',
    '| --- | --- | --- | --- | --- |',
    normalResultRows,
    '',
    `- 正常样本误报校验：${normalCheckText}`,
    '',
    '### 异常样本复测结果',
    '',
    `- 评分方法：${report.score_result.score_method}`,
    `- 异常分数：${report.score_result.anomaly_score.toFixed(2)}`,
    `- 判断状态：${report.score_result.severity_text}`,
    `- 是否告警：${report.score_result.alarm_text}`,
    '',
    '## 结论',
    '',
    report.overall_status === 'pass'
      ? '- 离线样本验证通过：正常样本未误报，异常样本已被模型识别为非正常声音。'
      : '- 离线样本需要复核：请确认正常样本未被误报、异常样本达到预警或严重状态，再交给现场试运行。',
    '',
  ].join('\n')
}
