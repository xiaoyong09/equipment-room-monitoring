<template>
  <div class="page-container">
    <div class="page-header audio-header">
      <div>
        <h2 class="page-title">声纹监测</h2>
        <div class="page-subtitle">配置设备房声音点位、音频流检测、正常基线和联动摄像头</div>
      </div>
      <div class="header-actions">
        <el-button @click="loadData">刷新</el-button>
        <el-button type="primary" @click="showAddDialog">
          <el-icon><Plus /></el-icon>
          新增声纹点位
        </el-button>
      </div>
    </div>

    <el-alert
      title="声音异常报警已保留"
      description="这里监测设备声音并生成候选异常告警；关闭系统语音播报不会关闭声音异常监测。优先复用摄像机音频，按实际工况建立正常基线。当前采用间隔采样，只累计实际采到的异常音频秒数，不能证明采样间隔内声音持续异常或设备安全。"
      type="info"
      :closable="false"
      show-icon
      class="audio-monitoring-alert"
    />

    <div class="audio-monitor-summary">
      <section v-for="source in displayAudioSources" :key="source.id" class="audio-monitor-card" :data-source-id="source.id">
        <div class="audio-monitor-card__head">
          <strong>{{ getDisplayAudioSourceName(source) }}</strong>
          <el-tag :type="monitorDisplay(source).type">{{ monitorDisplay(source).text }}</el-tag>
        </div>
        <p>当前异常分数：{{ monitorDisplay(source).score == null ? '不可用' : monitorDisplay(source).score.toFixed(2) }}</p>
        <p>{{ monitorDisplay(source).detail }}</p>
        <p>实际监测工况：{{ getAudioOperatingConditionLabel(source.monitoring?.operating_condition || source.baseline_profile?.active_condition) }}；最近检查：{{ source.monitoring?.last_checked_at || '尚无检查' }}</p>
      </section>
    </div>

    <div class="table-container">
      <el-table :data="displayAudioSources" v-loading="loading">
        <el-table-column label="点位名称" min-width="180">
          <template #default="{ row }">{{ getDisplayAudioSourceName(row) }}</template>
        </el-table-column>
        <el-table-column prop="source_kind" label="接入方式" width="150">
          <template #default="{ row }">{{ getSourceKindText(row.source_kind) }}</template>
        </el-table-column>
        <el-table-column label="机房" width="130">
          <template #default="{ row }">{{ getDisplayRoomName(row.room) }}</template>
        </el-table-column>
        <el-table-column label="安装位置" min-width="160">
          <template #default="{ row }">{{ getDisplayLocationName(row.location) }}</template>
        </el-table-column>
        <el-table-column label="当前工况" width="170">
          <template #default="{ row }">
            <el-select v-model="operatingConditionBySource[row.id]" size="small" :disabled="monitorLoadingId === row.id" @change="applyOperatingCondition(row)">
              <el-option
                v-for="condition in sourceOperatingConditions(row)"
                :key="condition.value"
                :label="condition.label"
                :value="condition.value"
              />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column prop="baseline_status" label="正常基线" width="120">
          <template #default="{ row }">
            <el-tag :type="getBaseTag(row.baseline_status)">{{ getBaseText(row.baseline_status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="current_score" label="异常分数" width="120">
          <template #default="{ row }">
            {{ monitorDisplay(row).score == null ? '-' : monitorDisplay(row).score.toFixed(2) }}
          </template>
        </el-table-column>
        <el-table-column prop="linked_camera_id" label="联动摄像头" min-width="160">
          <template #default="{ row }">{{ getCameraName(row.linked_camera_id) }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="getStatusTag(row)">{{ getStatusText(row) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="监测说明" min-width="240">
          <template #default="{ row }">{{ monitorDisplay(row).detail }}</template>
        </el-table-column>
        <el-table-column label="操作" width="420" fixed="right">
          <template #default="{ row }">
            <div class="audio-actions">
              <el-button size="small" @click="testStream(row)">音频流检测</el-button>
              <el-button
                v-if="!isSourceMonitoring(row)"
                size="small"
                type="success"
                :disabled="row.baseline_status !== 'ready' || !canUseAudioStream(row)"
                :loading="monitorLoadingId === row.id"
                @click="startSourceMonitoring(row)"
              >
                开始监测
              </el-button>
              <el-button
                v-else
                size="small"
                type="warning"
                :loading="monitorLoadingId === row.id"
                @click="stopSourceMonitoring(row)"
              >
                停止监测
              </el-button>
              <el-button
                size="small"
                type="primary"
                :disabled="!canUseAudioStream(row)"
                :loading="baseCaptureLoadingId === row.id"
                @click="openBaseDialog(row)"
              >
                采集正常声音
              </el-button>
              <el-button
                size="small"
                type="primary"
                plain
                :disabled="!canUseAudioStream(row)"
                :loading="modelTrainingLoadingId === row.id"
                @click="trainModelFromStream(row)"
              >
                训练声纹模型
              </el-button>
              <el-button size="small" @click="openBaseDialog(row)">正常基线</el-button>
              <el-button size="small" @click="openOfflineDialog(row)">离线样本验证</el-button>
              <el-button size="small" @click="openScoreDialog(row)">评分测试</el-button>
              <el-button size="small" @click="editSource(row)">编辑</el-button>
              <el-popconfirm title="确定删除该声纹点位吗？" @confirm="deleteSource(row.id)">
                <template #reference>
                  <el-button type="danger" size="small">删除</el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="dialogVisible" :title="isEdit ? '编辑声纹点位' : '新增声纹点位'" width="620px">
      <el-form :model="form" label-width="120px">
        <el-form-item label="点位名称" required>
          <el-input v-model="form.name" placeholder="例如：1号配电柜声纹" />
        </el-form-item>
        <el-form-item label="接入方式">
          <el-select v-model="form.source_kind">
            <el-option label="摄像头音频口" value="ipc_audio" />
            <el-option label="IP音频编码器" value="ip_audio_encoder" />
            <el-option label="RTSP音频流" value="rtsp" />
            <el-option label="测试文件" value="file" />
          </el-select>
        </el-form-item>
        <el-form-item label="音频流地址">
          <el-input v-model="form.stream_url" placeholder="rtsp://..." />
        </el-form-item>
        <el-form-item v-if="audioStreamHint" label="流来源提示">
          <el-alert type="info" :closable="false" show-icon :title="audioStreamHint" />
        </el-form-item>
        <el-form-item label="机房">
          <el-input v-model="form.room" />
        </el-form-item>
        <el-form-item label="安装位置">
          <el-input v-model="form.location" />
        </el-form-item>
        <el-form-item label="联动摄像头">
          <el-select v-model="form.linked_camera_id" clearable filterable placeholder="选择报警抓拍摄像头">
            <el-option label="不联动摄像头" value="" />
            <el-option v-for="camera in cameras" :key="camera.id" :label="getDisplayCameraName(camera)" :value="camera.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用报警">
          <el-switch v-model="form.is_enabled" />
        </el-form-item>
        <el-form-item label="维护抑制至">
          <el-date-picker
            v-model="form.maintenance_suppressed_until"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            clearable
            placeholder="留空表示不抑制"
          />
        </el-form-item>
        <el-form-item label="采样率">
          <el-input-number v-model="form.sample_rate" :min="8000" :max="48000" :step="1000" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.notes" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="streamVisible" title="音频流检测结果" width="760px">
      <el-descriptions v-if="streamResult" :column="1" border>
        <el-descriptions-item label="检测状态">{{ getStreamStatusText(streamResult.status) }}</el-descriptions-item>
        <el-descriptions-item label="诊断结论">{{ streamResult.diagnosis_summary || '-' }}</el-descriptions-item>
        <el-descriptions-item label="是否执行">{{ streamResult.executed ? '已执行拉流检测' : '仅生成检测命令' }}</el-descriptions-item>
        <el-descriptions-item label="返回码">{{ streamResult.returncode ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="音轨识别">{{ streamResult.audio_stream_present ? '已识别到音轨' : '未识别到音轨' }}</el-descriptions-item>
        <el-descriptions-item label="声音采样">{{ getSignalDetectedText(streamResult) }}</el-descriptions-item>
        <el-descriptions-item label="检测命令">
          <pre class="audio-code">{{ (streamResult.command || []).join(' ') }}</pre>
        </el-descriptions-item>
        <el-descriptions-item label="取流来源">{{ getStreamResolutionText(streamResult) }}</el-descriptions-item>
        <el-descriptions-item label="排查建议">
          <div v-if="streamResult.recommendations?.length" class="audio-recommendations">
            <div v-for="(item, index) in streamResult.recommendations" :key="`${index}-${item}`">{{ index + 1 }}. {{ item }}</div>
          </div>
          <span v-else>-</span>
        </el-descriptions-item>
        <el-descriptions-item label="诊断输出">
          <pre class="audio-code">{{ streamResult.stderr_excerpt || streamResult.stdout_excerpt || '-' }}</pre>
        </el-descriptions-item>
        <el-descriptions-item v-if="streamResult.attempted_streams?.length" label="尝试流诊断">
          <div class="attempted-streams">
            <div
              v-for="(item, index) in streamResult.attempted_streams"
              :key="`${item.source}-${index}`"
              class="attempted-stream-item"
            >
              <div class="attempted-stream-item__title">{{ index + 1 }}. {{ getAttemptedStreamSourceText(item) }}</div>
              <div class="attempted-stream-item__meta">结果：{{ getStreamStatusText(item.status) }} / {{ item.diagnosis_summary || item.diagnosis_code || '-' }}</div>
              <div class="attempted-stream-item__meta">采样：{{ getAttemptedSignalText(item) }}</div>
              <div class="attempted-stream-item__meta">地址：{{ item.stream_url || '-' }}</div>
            </div>
          </div>
          <div v-if="getAttemptedStreamReviewNote(streamResult)" class="attempted-stream-note">{{ getAttemptedStreamReviewNote(streamResult) }}</div>
        </el-descriptions-item>
      </el-descriptions>
    </el-dialog>

    <el-dialog v-model="baseVisible" title="正常基线配置" width="min(760px, calc(100vw - 24px))" top="5vh" class="audio-baseline-dialog">
      <el-form label-width="112px">
        <el-form-item label="采集模式">
          <el-select v-model="baseCaptureMode">
            <el-option label="现场验收（至少 30 分钟）" value="field" />
            <el-option label="普通调试（允许短采）" value="debug" />
          </el-select>
        </el-form-item>
        <el-form-item label="当前工况">
          <el-select v-model="baseOperatingCondition" filterable allow-create>
            <el-option
              v-for="condition in audioOperatingConditions"
              :key="condition.value"
              :label="condition.label"
              :value="condition.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="本点必采工况">
          <el-select v-model="baseRequiredConditions" multiple filterable allow-create placeholder="按本机房设备配置选择或输入工况">
            <el-option v-for="condition in audioOperatingConditions" :key="condition.value" :label="condition.label" :value="condition.value" />
          </el-select>
          <span class="baseline-actions__hint">逐工况建库；标签不能代替实际录音。短暂启停、阀门声先用调试模式采样，尚无事件级验收。</span>
        </el-form-item>
        <el-form-item label="基线覆盖标签">
          <el-select v-model="baseCoverageTags" multiple filterable allow-create placeholder="选择本次真实覆盖的工况标签">
            <el-option
              v-for="condition in audioOperatingConditions"
              :key="condition.value"
              :label="condition.label"
              :value="condition.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="确认正常">
          <el-switch v-model="baseConfirmedNormal" />
          <span class="baseline-actions__hint">仅在设备、人员和环境已确认正常时允许写入基线。</span>
        </el-form-item>
      </el-form>
      <div class="capture-panel">
        <span class="capture-panel__label">采集时长</span>
        <el-input-number
          v-model="baseCaptureSeconds"
          :min="baseCaptureMode === 'field' ? 1800 : 3"
          :max="baseCaptureMode === 'field' ? 7200 : 900"
          :step="baseCaptureMode === 'field' ? 300 : 1"
        />
        <el-button
          type="primary"
          :disabled="!canUseAudioStream(selectedSource)"
          :loading="baseCaptureLoading"
          @click="captureBaseFromStream(selectedSource)"
        >
          采集正常声音
        </el-button>
        <span class="capture-panel__label">模型时长</span>
        <el-input-number v-model="modelTrainingSeconds" :min="6" :max="180" :step="6" />
        <el-button
          type="primary"
          plain
          :disabled="!canUseAudioStream(selectedSource)"
          :loading="modelTrainingLoadingId === selectedSource?.id"
          @click="trainModelFromStream(selectedSource)"
        >
          训练声纹模型
        </el-button>
      </div>
      <el-alert type="info" :closable="false" show-icon title="可先从音频流采集正常声音生成基线，也可训练声纹模型用于后续优先评分；下方特征数组用于调试或离线样本导入。" />
      <el-alert class="dialog-gap" type="warning" :closable="false" title="采集前请停止本点监测。工况需人工选择，尚不支持自动判断水泵启停或止回阀事件。调试基线就绪不等于现场验收通过。" />
      <div class="dialog-gap">
        <strong>现场正常录音（{{ normalRecordings.length }} 条）</strong>
        <p>保存原始 WAV 和工况、时长、哈希，便于回听复核；请纳入项目备份与存储管理。</p>
        <p v-if="normalRecordingsError">{{ normalRecordingsError }}</p>
        <div v-for="recording in normalRecordings" :key="recording.id" class="dialog-gap">
          <p>{{ getAudioOperatingConditionLabel(recording.operating_condition) }} · {{ recording.captured_at }} · 实录 {{ Number(recording.actual_duration_seconds).toFixed(1) }} 秒</p>
          <audio v-if="recording.audio_available" controls preload="none" :src="normalRecordingUrl(recording.id)" style="max-width: 100%" />
          <p v-else>录音文件缺失，不能回听</p>
        </div>
      </div>
      <el-input v-model="baseText" type="textarea" :rows="12" class="dialog-gap" />
      <template #footer>
        <el-button @click="baseVisible = false">取消</el-button>
        <el-button type="primary" @click="submitBaseProfile">生成正常基线</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="scoreVisible" title="声纹评分测试" width="700px">
      <el-alert type="info" :closable="false" show-icon title="输入当前声音特征，系统会按正常基线计算异常分数并按阈值判断是否报警。" />
      <el-input v-model="scoreText" type="textarea" :rows="8" class="dialog-gap" />
      <template #footer>
        <el-button @click="scoreVisible = false">取消</el-button>
        <el-button type="primary" @click="submitScore">计算并上报告警</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="offlineVisible" title="离线样本验证" width="760px">
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="硬件未到位时，可先用服务器本地 WAV 样本训练声纹模型并验证异常评分。"
      />
      <el-form label-width="120px" class="dialog-gap">
        <el-form-item label="样本目录">
          <div class="offline-sample-row">
            <el-input v-model="offlineSampleOutputDir" placeholder="samples/audio-offline" />
            <el-input-number v-model="offlineSampleSeconds" :min="1" :max="30" :step="1" />
            <el-button
              type="primary"
              plain
              :loading="offlineSampleGenerateLoading"
              @click="generateOfflineSamples"
            >
              生成示例样本
            </el-button>
          </div>
        </el-form-item>
        <el-form-item label="正常样本路径">
          <el-input
            v-model="offlineNormalFilesText"
            type="textarea"
            :rows="4"
            placeholder="每行一个 16kHz/16-bit WAV 文件路径，例如 samples/audio-offline/normal_motor_120hz.wav"
          />
        </el-form-item>
        <el-form-item label="异常样本路径">
          <el-input
            v-model="offlineScoreFile"
            placeholder="例如 samples/audio-offline/abnormal_high_frequency_2400hz.wav"
          />
        </el-form-item>
        <el-form-item label="训练灵敏度">
          <el-input-number v-model="offlineThresholdSigma" :min="1" :max="6" :step="0.5" />
        </el-form-item>
      </el-form>
      <el-descriptions v-if="offlineScoreResult" :column="1" border class="dialog-gap">
        <el-descriptions-item label="评分方法">{{ offlineScoreResult.score_method || '-' }}</el-descriptions-item>
        <el-descriptions-item label="异常分数">{{ Number(offlineScoreResult.anomaly_score || 0).toFixed(2) }}</el-descriptions-item>
        <el-descriptions-item label="判断状态">{{ getSeverityText(offlineScoreResult.severity) }}</el-descriptions-item>
        <el-descriptions-item label="是否报警">{{ offlineScoreResult.alarm_created ? '已触发' : '未触发' }}</el-descriptions-item>
      </el-descriptions>
      <div v-if="offlineNormalScoreResults.length" class="dialog-gap">
        <div class="capture-panel__label">正常样本复测结果</div>
        <el-table :data="offlineNormalScoreResults" size="small" border>
          <el-table-column prop="file_path" label="样本路径" min-width="260" />
          <el-table-column prop="anomaly_score" label="异常分数" width="110">
            <template #default="{ row }">{{ Number(row.anomaly_score || 0).toFixed(2) }}</template>
          </el-table-column>
          <el-table-column prop="severity" label="判断状态" width="100">
            <template #default="{ row }">
              <el-tag :type="getSeverityTag(row.severity)">{{ getSeverityText(row.severity) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="alarm_created" label="是否报警" width="100">
            <template #default="{ row }">{{ row.alarm_created ? '已触发' : '未触发' }}</template>
          </el-table-column>
        </el-table>
      </div>
      <div v-if="offlineReportText" class="dialog-gap">
        <div class="capture-panel__label">报告预览</div>
        <pre class="audio-code offline-report-preview">{{ offlineReportText }}</pre>
      </div>
      <template #footer>
        <el-button @click="offlineVisible = false">取消</el-button>
        <el-button
          type="primary"
          plain
          :loading="offlineTrainLoading"
          @click="trainOfflineModel"
        >
          训练离线模型
        </el-button>
        <el-button
          type="primary"
          :loading="offlineFlowLoading"
          @click="runOneClickOfflineValidation"
        >
          一键离线验证
        </el-button>
        <el-button
          :loading="offlineNormalScoreLoading"
          @click="scoreOfflineNormalSamples"
        >
          验证正常样本
        </el-button>
        <el-button
          type="primary"
          :loading="offlineScoreLoading"
          @click="scoreOfflineSample"
        >
          验证异常样本
        </el-button>
        <el-button
          :disabled="!offlineScoreResult"
          @click="generateOfflineReport"
        >
          生成验证报告
        </el-button>
        <el-button
          type="success"
          :disabled="!offlineReportText"
          @click="downloadOfflineReport"
        >
          下载报告
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { audioMonitoringDisplay } from '@/utils/audioMonitoringStatus'
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElPopconfirm,
  ElSelect,
  ElSwitch,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { audioSourceApi, cameraApi } from '@/api'
import {
  buildAudioOfflineValidationReport,
  renderAudioOfflineValidationReportMarkdown
} from '@/utils/audioOfflineValidationReport'
import { runAudioOfflineValidationFlow } from '@/utils/audioOfflineValidationFlow'
import {
  buildAttemptedStreamReviewNote,
  getAudioProbeStatusText,
  getAudioSignalSummary,
  getAudioStreamResolutionText,
  getAudioStreamSourceText
} from '@/utils/audioStreamDiagnostics'
import {
  getDisplayAudioSourceName,
  getDisplayCameraName,
  getDisplayLocationName,
  getDisplayRoomName
} from '@/utils/monitorDisplay'
import {
  AUDIO_OPERATING_CONDITIONS,
  LEGACY_FIELD_AUDIO_CONDITIONS,
  getAudioOperatingConditionLabel,
  buildAudioFieldOptions as buildAudioOptions
} from '@/utils/audioOperatingConditions'

const loading = ref(false)
const audioSources = ref([])
const cameras = ref([])
const dialogVisible = ref(false)
const streamVisible = ref(false)
const baseVisible = ref(false)
const scoreVisible = ref(false)
const offlineVisible = ref(false)
const streamResult = ref(null)
const offlineScoreResult = ref(null)
const offlineNormalScoreResults = ref([])
const offlineReportText = ref('')
const selectedSource = ref(null)
const isEdit = ref(false)
const editId = ref('')

const form = ref(createEmptyForm())
const baseText = ref(createBaseSampleText())
const baseCaptureSeconds = ref(1800)
const baseCaptureMode = ref('field')
const baseOperatingCondition = ref('day')
const baseCoverageTags = ref([])
const baseRequiredConditions = ref([...LEGACY_FIELD_AUDIO_CONDITIONS])
const normalRecordings = ref([])
const normalRecordingsError = ref('')
const baseConfirmedNormal = ref(false)
const operatingConditionBySource = ref({})
const modelTrainingSeconds = ref(30)
const baseCaptureLoading = ref(false)
const baseCaptureLoadingId = ref('')
const modelTrainingLoadingId = ref('')
const offlineTrainLoading = ref(false)
const offlineScoreLoading = ref(false)
const offlineNormalScoreLoading = ref(false)
const offlineFlowLoading = ref(false)
const offlineSampleGenerateLoading = ref(false)
const monitorLoadingId = ref('')
const offlineSampleOutputDir = ref('samples/audio-offline')
const offlineSampleSeconds = ref(3)
const offlineNormalFilesText = ref('samples/audio-offline/normal_motor_120hz.wav\nsamples/audio-offline/normal_motor_125hz.wav')
const offlineScoreFile = ref('samples/audio-offline/abnormal_high_frequency_2400hz.wav')
const offlineThresholdSigma = ref(3)
const scoreText = ref(JSON.stringify({
  rms: 0.45,
  peak: 0.9,
  zero_crossing_rate: 0.2,
  high_band_ratio: 0.55
}, null, 2))

const cameraMap = computed(() => Object.fromEntries(cameras.value.map(camera => [camera.id, getDisplayCameraName(camera)])))
const displayAudioSources = computed(() => (
  Array.isArray(audioSources.value)
    ? [...audioSources.value].sort((left, right) => getDisplayAudioSourceName(left).localeCompare(getDisplayAudioSourceName(right), 'zh-CN'))
    : []
))
const audioStreamHint = computed(() => buildAudioStreamHint(form.value))
const audioOperatingConditions = AUDIO_OPERATING_CONDITIONS

function createEmptyForm() {
  return {
    name: '',
    source_kind: 'ipc_audio',
    stream_url: '',
    room: '',
    location: '',
    linked_camera_id: '',
    is_enabled: true,
    sample_rate: 16000,
    channel_count: 1,
    maintenance_suppressed_until: null,
    notes: ''
  }
}

function createBaseSampleText() {
  return JSON.stringify([
    { rms: 0.20, peak: 0.40, zero_crossing_rate: 0.05, high_band_ratio: 0.10 },
    { rms: 0.21, peak: 0.41, zero_crossing_rate: 0.052, high_band_ratio: 0.11 },
    { rms: 0.19, peak: 0.39, zero_crossing_rate: 0.048, high_band_ratio: 0.09 },
    { rms: 0.205, peak: 0.405, zero_crossing_rate: 0.051, high_band_ratio: 0.105 }
  ], null, 2)
}

const monitoringClock = ref(performance.now())
const monitoringReceivedAt = ref(performance.now())
let monitoringTimer = null
let loadingSources = false
function monitorDisplay(source) {
  return audioMonitoringDisplay(source, Math.max(0, (monitoringClock.value - monitoringReceivedAt.value) / 1000))
}

async function loadData(options = {}) {
  if (loadingSources) return
  loadingSources = true
  loading.value = true
  const requestedAt = performance.now()
  try {
    const [sources, cameraItems] = await Promise.all([
      audioSourceApi.getAll(),
      cameraApi.getAll()
    ])
    const transportSeconds = Math.max(0, (performance.now() - requestedAt) / 1000)
    audioSources.value = (sources || []).map(source => ({ ...source, monitoring: source.monitoring
      ? { ...source.monitoring, score_age_seconds: typeof source.monitoring.score_age_seconds === 'number'
          ? source.monitoring.score_age_seconds + transportSeconds : null } : undefined }))
    monitoringReceivedAt.value = performance.now()
    monitoringClock.value = monitoringReceivedAt.value
    const nextOperatingConditions = { ...operatingConditionBySource.value }
    for (const source of audioSources.value) {
      if (!nextOperatingConditions[source.id]) {
        nextOperatingConditions[source.id] = source?.monitoring?.operating_condition || source?.baseline_profile?.active_condition || 'day'
      }
    }
    operatingConditionBySource.value = nextOperatingConditions
    cameras.value = cameraItems || []
  } catch (error) {
    if (!options.silent) ElMessage.error(error.response?.data?.detail || '加载声纹点位失败')
  } finally {
    loadingSources = false
    loading.value = false
  }
}

function showAddDialog() {
  isEdit.value = false
  editId.value = ''
  form.value = createEmptyForm()
  dialogVisible.value = true
}

function editSource(source) {
  isEdit.value = true
  editId.value = source.id
  form.value = {
    ...createEmptyForm(),
    ...source
  }
  dialogVisible.value = true
}

function buildEditableAudioSourcePayload(source) {
  return {
    name: source?.name || '',
    source_kind: source?.source_kind || 'rtsp',
    stream_url: source?.stream_url || '',
    room: source?.room || '',
    location: source?.location || '',
    linked_camera_id: source?.linked_camera_id || '',
    is_enabled: source?.is_enabled !== false,
    sample_rate: Number(source?.sample_rate || 16000),
    channel_count: Number(source?.channel_count || 1),
    warning_threshold: source?.warning_threshold ?? null,
    critical_threshold: source?.critical_threshold ?? null,
    consecutive_seconds: Number(source?.consecutive_seconds || 3),
    smoothing_seconds: Number(source?.smoothing_seconds || 3),
    maintenance_suppressed_until: source?.maintenance_suppressed_until || null,
    notes: source?.notes || ''
  }
}

function canUseAudioStream(source) {
  return Boolean(source?.stream_url || source?.linked_camera_id)
}

function buildAudioStreamHint(source) {
  if (!source) {
    return ''
  }
  if (source.stream_url) {
    return '已填写独立音频流地址，系统将优先使用当前 RTSP 地址采集声音。'
  }
  if (source.linked_camera_id) {
    const cameraName = getCameraName(source.linked_camera_id)
    return `未单独填写音频流地址，系统将自动复用联动摄像头 ${cameraName} 的主码流进行声音采集。`
  }
  return '请填写音频流地址，或至少绑定一个联动摄像头供系统自动复用其主码流。'
}

async function submitForm() {
  if (!form.value.name) {
    ElMessage.warning('请填写点位名称')
    return
  }
  try {
    const payload = buildEditableAudioSourcePayload(form.value)
    if (isEdit.value) {
      await audioSourceApi.update(editId.value, payload)
      ElMessage.success('声纹点位已更新')
    } else {
      await audioSourceApi.create(payload)
      ElMessage.success('声纹点位已创建')
    }
    dialogVisible.value = false
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存声纹点位失败')
  }
}

async function testStream(source) {
  try {
    streamResult.value = await audioSourceApi.testStream(source.id, { execute: true, timeout_seconds: 8 })
    await loadData()
    streamVisible.value = true
    if (streamResult.value.status === 'ok') {
      ElMessage.success('音频流检测通过')
    } else {
      ElMessage.warning('音频流检测未通过，请查看诊断输出')
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '音频流检测失败')
  }
}

function isSourceMonitoring(source) {
  return Boolean(source?.monitoring?.running)
}

async function startSourceMonitoring(source) {
  monitorLoadingId.value = source.id
  try {
    await audioSourceApi.startMonitoring(source.id, {
      intervalSeconds: 5,
      sampleSeconds: 1,
      operatingCondition: operatingConditionBySource.value[source.id] || 'day'
    })
    ElMessage.success('声纹监测已启动')
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动声纹监测失败')
  } finally {
    monitorLoadingId.value = ''
  }
}

function applyOperatingCondition(source) {
  if (isSourceMonitoring(source)) return startSourceMonitoring(source)
}

async function stopSourceMonitoring(source) {
  monitorLoadingId.value = source.id
  try {
    await audioSourceApi.stopMonitoring(source.id)
    ElMessage.success('声纹监测已停止')
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '停止声纹监测失败')
  } finally {
    monitorLoadingId.value = ''
  }
}

function openBaseDialog(source) {
  selectedSource.value = source
  baseText.value = createBaseSampleText()
  baseCaptureMode.value = 'field'
  baseCaptureSeconds.value = 1800
  baseOperatingCondition.value = source.monitoring?.operating_condition || source.baseline_profile?.active_condition || operatingConditionBySource.value[source?.id] || 'day'
  baseCoverageTags.value = [baseOperatingCondition.value]
  baseConfirmedNormal.value = false
  baseRequiredConditions.value = [...(source.baseline_profile?.required_operating_conditions || LEGACY_FIELD_AUDIO_CONDITIONS)]
  normalRecordings.value = []
  normalRecordingsError.value = ''
  audioSourceApi.getNormalRecordings(source.id).then(records => {
    if (selectedSource.value?.id === source.id) normalRecordings.value = records
  }).catch(() => {
    if (selectedSource.value?.id === source.id) normalRecordingsError.value = '正常录音列表读取失败，请重新打开重试'
  })
  baseVisible.value = true
}

function normalRecordingUrl(recordingId) {
  return `/api/audio-sources/${encodeURIComponent(selectedSource.value?.id || '')}/normal-recordings/${encodeURIComponent(recordingId)}/audio`
}

function sourceOperatingConditions(source) {
  const values = new Set(audioOperatingConditions.map(item => item.value))
  const extra = [...(source.baseline_profile?.required_operating_conditions || []),
    ...Object.keys(source.baseline_profile?.operating_profiles || {})]
  return [...audioOperatingConditions, ...extra.filter(value => {
    if (values.has(value)) return false
    values.add(value)
    return true
  }).map(value => ({ value, label: value }))]
}

async function captureBaseFromStream(source) {
  if (!source) {
    return
  }
  const options = buildAudioOptions({
    operatingCondition: baseOperatingCondition.value,
    coverageTags: baseCoverageTags.value,
    confirmedNormal: baseConfirmedNormal.value,
    captureMode: baseCaptureMode.value,
    durationSeconds: baseCaptureSeconds.value
  })
  if (!options.confirmedNormal) {
    ElMessage.warning('请确认当前设备及环境处于正常状态后再采集基线')
    return
  }
  if (!baseRequiredConditions.value.length) {
    ElMessage.warning('请选择本点需要采集的工况')
    return
  }
  baseCaptureLoading.value = true
  baseCaptureLoadingId.value = source.id
  try {
    const updated = await audioSourceApi.captureBaseProfile(source.id, {
      durationSeconds: options.durationSeconds,
      windowSeconds: 1,
      thresholdSigma: 3,
      minSamples: options.enforceFieldCoverage ? 1500 : Math.min(60, Math.max(3, Math.floor(options.durationSeconds))),
      timeoutSeconds: options.durationSeconds + 20,
      operatingCondition: options.operatingCondition,
      coverageTags: options.coverageTags,
      confirmedNormal: options.confirmedNormal,
      enforceFieldCoverage: options.enforceFieldCoverage,
      requiredOperatingConditions: baseRequiredConditions.value
    })
    if (updated.baseline_status === 'ready') ElMessage.success('正常录音已保存，基线可用于调试；仍需独立现场验收')
    else ElMessage.warning('正常录音已保存，基线尚未就绪，请核对缺失工况、实录时长和音质')
    baseVisible.value = false
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '采集正常声音失败')
  } finally {
    baseCaptureLoading.value = false
    baseCaptureLoadingId.value = ''
  }
}

async function trainModelFromStream(source) {
  if (!source) {
    return
  }
  const seconds = Number(modelTrainingSeconds.value) || 30
  modelTrainingLoadingId.value = source.id
  try {
    await audioSourceApi.trainAutoencoderModel(source.id, {
      durationSeconds: seconds,
      thresholdSigma: 3,
      latentDim: 8,
      timeoutSeconds: seconds + 20
    })
    ElMessage.success('声纹模型训练完成，后续监测将优先使用模型评分')
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '训练声纹模型失败')
  } finally {
    modelTrainingLoadingId.value = ''
  }
}

async function submitBaseProfile() {
  try {
    const rows = JSON.parse(baseText.value)
    if (!Array.isArray(rows)) {
      throw new Error('正常基线样本必须是数组')
    }
    const options = buildAudioOptions({
      operatingCondition: baseOperatingCondition.value,
      coverageTags: baseCoverageTags.value,
      confirmedNormal: baseConfirmedNormal.value,
      captureMode: 'debug',
      durationSeconds: baseCaptureSeconds.value
    })
    if (!options.confirmedNormal) {
      throw new Error('请确认当前设备及环境处于正常状态后再写入基线')
    }
    await audioSourceApi.updateBaseProfile(selectedSource.value.id, rows, {
      thresholdSigma: 2,
      operatingCondition: options.operatingCondition,
      coverageTags: options.coverageTags,
      confirmedNormal: options.confirmedNormal,
      enforceFieldCoverage: false,
      captureDurationSeconds: options.durationSeconds,
      requiredOperatingConditions: baseRequiredConditions.value
    })
    ElMessage.success('正常基线已生成')
    baseVisible.value = false
    await loadData()
  } catch (error) {
    ElMessage.error(error.message || error.response?.data?.detail || '生成正常基线失败')
  }
}

function openScoreDialog(source) {
  selectedSource.value = source
  scoreVisible.value = true
}

function openOfflineDialog(source) {
  selectedSource.value = source
  offlineScoreResult.value = null
  offlineNormalScoreResults.value = []
  offlineReportText.value = ''
  offlineVisible.value = true
}

function getOfflineNormalFiles() {
  return String(offlineNormalFilesText.value || '')
    .split(/\r?\n/)
    .map(item => item.trim())
    .filter(Boolean)
}

async function generateOfflineSamples() {
  offlineSampleGenerateLoading.value = true
  try {
    const result = await audioSourceApi.generateOfflineSamples({
      outputDir: offlineSampleOutputDir.value,
      seconds: Number(offlineSampleSeconds.value) || 3
    })
    offlineNormalFilesText.value = (result.normal_files || []).join('\n')
    offlineScoreFile.value = result.abnormal_file || offlineScoreFile.value
    offlineReportText.value = ''
    offlineScoreResult.value = null
    offlineNormalScoreResults.value = []
    ElMessage.success('示例样本已生成并回填路径')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '生成示例样本失败')
  } finally {
    offlineSampleGenerateLoading.value = false
  }
}

async function trainOfflineModel() {
  const files = getOfflineNormalFiles()
  if (!selectedSource.value || files.length === 0) {
    ElMessage.warning('请填写正常样本路径')
    return
  }
  offlineTrainLoading.value = true
  try {
    await audioSourceApi.trainAutoencoderModelFromFiles(selectedSource.value.id, files, {
      thresholdSigma: Number(offlineThresholdSigma.value) || 3,
      latentDim: 8
    })
    offlineNormalScoreResults.value = []
    offlineScoreResult.value = null
    offlineReportText.value = ''
    ElMessage.success('离线声纹模型训练完成')
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '训练离线声纹模型失败')
  } finally {
    offlineTrainLoading.value = false
  }
}

async function scoreOfflineNormalSamples() {
  const files = getOfflineNormalFiles()
  if (!selectedSource.value || files.length === 0) {
    ElMessage.warning('请填写正常样本路径')
    return
  }
  offlineNormalScoreLoading.value = true
  try {
    const results = []
    for (const filePath of files) {
      const result = await audioSourceApi.scoreAutoencoderFile(
        selectedSource.value.id,
        filePath,
        { allowAlarm: false }
      )
      results.push({
        ...result,
        file_path: result.file_path || result.features?.file_path || filePath
      })
    }
    offlineNormalScoreResults.value = results
    offlineReportText.value = ''
    const abnormalCount = results.filter(item => item.severity !== 'normal' || item.alarm_created).length
    if (abnormalCount > 0) {
      ElMessage.warning(`正常样本复测发现 ${abnormalCount} 个疑似误报，请调整样本或灵敏度`)
    } else {
      ElMessage.success('正常样本复测通过，未触发误报')
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '验证正常样本失败')
  } finally {
    offlineNormalScoreLoading.value = false
  }
}

async function scoreOfflineSample() {
  if (!selectedSource.value || !String(offlineScoreFile.value || '').trim()) {
    ElMessage.warning('请填写异常样本路径')
    return
  }
  offlineScoreLoading.value = true
  try {
    offlineScoreResult.value = await audioSourceApi.scoreAutoencoderFile(
      selectedSource.value.id,
      offlineScoreFile.value.trim(),
      { allowAlarm: true }
    )
    offlineReportText.value = ''
    ElMessage.success(`离线异常评分 ${Number(offlineScoreResult.value.anomaly_score).toFixed(2)}，状态：${getSeverityText(offlineScoreResult.value.severity)}`)
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '验证异常样本失败')
  } finally {
    offlineScoreLoading.value = false
  }
}

async function runOneClickOfflineValidation() {
  if (!selectedSource.value) {
    ElMessage.warning('请先选择声纹点位')
    return
  }
  offlineFlowLoading.value = true
  offlineReportText.value = ''
  offlineScoreResult.value = null
  offlineNormalScoreResults.value = []
  try {
    const result = await runAudioOfflineValidationFlow({
      api: audioSourceApi,
      source: selectedSource.value,
      outputDir: offlineSampleOutputDir.value,
      seconds: Number(offlineSampleSeconds.value) || 3,
      thresholdSigma: Number(offlineThresholdSigma.value) || 3,
      latentDim: 8
    })
    offlineNormalFilesText.value = result.normalFiles.join('\n')
    offlineScoreFile.value = result.abnormalFile
    offlineNormalScoreResults.value = result.normalScoreResults
    offlineScoreResult.value = result.scoreResult
    offlineReportText.value = result.reportText
    await loadData()
    if (result.report.overall_status === 'pass') {
      ElMessage.success('一键离线验证完成：正常样本未误报，异常样本已识别')
    } else {
      ElMessage.warning('一键离线验证完成，但结果需要复核')
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '一键离线验证失败')
  } finally {
    offlineFlowLoading.value = false
  }
}

function generateOfflineReport() {
  if (!selectedSource.value || !offlineScoreResult.value) {
    ElMessage.warning('请先完成异常样本验证')
    return
  }
  const report = buildAudioOfflineValidationReport({
    source: selectedSource.value,
    normalFiles: getOfflineNormalFiles(),
    abnormalFile: offlineScoreFile.value,
    thresholdSigma: offlineThresholdSigma.value,
    normalScoreResults: offlineNormalScoreResults.value,
    scoreResult: offlineScoreResult.value
  })
  offlineReportText.value = renderAudioOfflineValidationReportMarkdown(report)
  ElMessage.success('验证报告已生成')
}

function downloadOfflineReport() {
  if (!offlineReportText.value) {
    ElMessage.warning('请先生成验证报告')
    return
  }
  const blob = new Blob([offlineReportText.value], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  const sourceName = String(selectedSource.value?.name || '声纹点位').replace(/[\\/:*?"<>|]/g, '_')
  link.href = url
  link.download = `${sourceName}-声纹离线样本验证报告.md`
  link.click()
  URL.revokeObjectURL(url)
}

async function submitScore() {
  try {
    const features = JSON.parse(scoreText.value)
    const result = await audioSourceApi.reportScore(selectedSource.value.id, { features })
    ElMessage.success(`异常分数 ${Number(result.anomaly_score).toFixed(2)}，状态：${getSeverityText(result.severity)}`)
    scoreVisible.value = false
    await loadData()
  } catch (error) {
    ElMessage.error(error.message || error.response?.data?.detail || '声纹评分失败')
  }
}

async function deleteSource(id) {
  try {
    await audioSourceApi.delete(id)
    ElMessage.success('声纹点位已删除')
    await loadData()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除声纹点位失败')
  }
}

function getCameraName(cameraId) {
  if (!cameraId) {
    return '-'
  }
  return cameraMap.value[cameraId] || cameraId
}

function getStreamResolutionText(result) {
  return getAudioStreamResolutionText(result)
}

function getSourceKindText(kind) {
  const map = {
    ipc_audio: '摄像头音频口',
    ip_audio_encoder: 'IP音频编码器',
    rtsp: 'RTSP音频流',
    file: '测试文件'
  }
  return map[kind] || kind || '-'
}

function getBaseText(status) {
  const map = {
    none: '未配置',
    collecting: '采集中',
    ready: '已就绪',
    failed: '需重采'
  }
  return map[status] || status || '未配置'
}

function getBaseTag(status) {
  const map = {
    ready: 'success',
    failed: 'danger',
    collecting: 'warning',
    none: 'info'
  }
  return map[status] || 'info'
}

function getStatusText(source) {
  return monitorDisplay(source).text
}

function getStatusTag(source) {
  return monitorDisplay(source).type
}

function getStreamStatusText(status) {
  return getAudioProbeStatusText(status)
}

function getSignalDetectedText(result) {
  return getAudioSignalSummary(result)
}

function getAttemptedSignalText(item) {
  return getAudioSignalSummary(item)
}

function getAttemptedStreamSourceText(item) {
  return getAudioStreamSourceText(item)
}

function getAttemptedStreamReviewNote(result) {
  return buildAttemptedStreamReviewNote(result)
}

function getSeverityText(severity) {
  const map = {
    normal: '正常',
    warning: '预警',
    critical: '严重'
  }
  return map[severity] || severity || '-'
}

function getSeverityTag(severity) {
  const map = {
    normal: 'success',
    warning: 'warning',
    critical: 'danger'
  }
  return map[severity] || 'info'
}

onMounted(() => {
  loadData()
  let ticks = 0
  monitoringTimer = window.setInterval(() => {
    monitoringClock.value = performance.now()
    if (++ticks % 5 === 0 && document.visibilityState === 'visible') loadData({ silent: true })
  }, 1000)
})
onUnmounted(() => window.clearInterval(monitoringTimer))
</script>

<style scoped lang="scss">
:global(.audio-baseline-dialog .el-dialog__body) { max-height: 70dvh; overflow-y: auto; overflow-wrap: anywhere; }
.audio-monitor-summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); gap: 12px; margin: 16px 0; }
.audio-monitor-card { min-width: 0; padding: 16px; background: white; border: 1px solid #dbe4f0; border-radius: 8px; }
.audio-monitor-card p { margin: 8px 0 0; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.audio-monitor-card__head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; }
.audio-header {
  gap: 16px;
}

.page-subtitle {
  margin-top: 4px;
  font-size: 13px;
  color: #64748b;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.dialog-gap {
  margin-top: 12px;
}

.capture-panel {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.capture-panel__label {
  color: #334155;
  font-size: 14px;
}

.audio-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.audio-actions :deep(.el-button) {
  margin-left: 0;
}

.offline-sample-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 8px;
  width: 100%;
}

.audio-code {
  margin: 0;
  padding: 8px;
  border-radius: 8px;
  background: #f1f5f9;
  color: #0f172a;
  white-space: pre-wrap;
  word-break: break-all;
}

.audio-recommendations {
  display: grid;
  gap: 6px;
  color: #0f172a;
}

.attempted-streams {
  display: grid;
  gap: 10px;
}

.attempted-stream-item {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid #dbe4f0;
  background: #f8fafc;
}

.attempted-stream-item__title {
  font-weight: 600;
  color: #0f172a;
}

.attempted-stream-item__meta {
  margin-top: 4px;
  color: #475569;
  word-break: break-all;
}

.attempted-stream-note {
  margin-top: 10px;
  color: #92400e;
}

.offline-report-preview {
  max-height: 260px;
  overflow: auto;
}

@media (max-width: 900px) {
  .header-actions {
    width: 100%;
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .offline-sample-row {
    grid-template-columns: 1fr;
  }
}
</style>
