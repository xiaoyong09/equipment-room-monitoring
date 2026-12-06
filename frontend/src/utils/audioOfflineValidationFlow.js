import {
  buildAudioOfflineValidationReport,
  renderAudioOfflineValidationReportMarkdown,
} from './audioOfflineValidationReport.js'

function normalizeGeneratedSamples(result = {}) {
  const normalFiles = Array.isArray(result.normal_files)
    ? result.normal_files.map(item => String(item || '').trim()).filter(Boolean)
    : []
  const abnormalFile = String(result.abnormal_file || '').trim()
  return { normalFiles, abnormalFile }
}

function attachScoreFilePath(result, filePath) {
  return {
    ...result,
    file_path: result?.file_path || result?.features?.file_path || filePath,
  }
}

export async function runAudioOfflineValidationFlow({
  api,
  source,
  outputDir = 'samples/audio-offline',
  seconds = 3,
  thresholdSigma = 3,
  latentDim = 8,
  checkedAt,
} = {}) {
  if (!source?.id) {
    throw new Error('请先选择声纹点位')
  }
  if (!api || typeof api.generateOfflineSamples !== 'function') {
    throw new Error('离线验证接口未就绪')
  }

  const generated = await api.generateOfflineSamples({
    outputDir,
    seconds: Number(seconds) || 3,
  })
  const { normalFiles, abnormalFile } = normalizeGeneratedSamples(generated)
  if (normalFiles.length === 0 || !abnormalFile) {
    throw new Error('未生成可用的正常和异常样本')
  }

  await api.trainAutoencoderModelFromFiles(source.id, normalFiles, {
    thresholdSigma: Number(thresholdSigma) || 3,
    latentDim,
  })

  const normalScoreResults = []
  for (const filePath of normalFiles) {
    const score = await api.scoreAutoencoderFile(source.id, filePath, { allowAlarm: false })
    normalScoreResults.push(attachScoreFilePath(score, filePath))
  }

  const scoreResult = attachScoreFilePath(
    await api.scoreAutoencoderFile(source.id, abnormalFile, { allowAlarm: true }),
    abnormalFile
  )

  const report = buildAudioOfflineValidationReport({
    source,
    normalFiles,
    abnormalFile,
    thresholdSigma,
    normalScoreResults,
    scoreResult,
    checkedAt,
  })
  const reportText = renderAudioOfflineValidationReportMarkdown(report)

  return {
    normalFiles,
    abnormalFile,
    normalScoreResults,
    scoreResult,
    report,
    reportText,
  }
}
