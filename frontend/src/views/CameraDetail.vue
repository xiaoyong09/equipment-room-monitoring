<template>
  <div class="page-container">
    <div class="page-header">
      <div class="header-main">
        <el-button @click="$router.back()">
          <el-icon><Back /></el-icon>
          返回
        </el-button>
        <h2 class="page-title">{{ getDisplayCameraTitle(camera) }}</h2>
        <el-tag v-if="camera" :type="getStatusTag(camera.status)">{{ getStatusText(camera.status) }}</el-tag>
      </div>
      <div v-if="camera" class="header-actions">
        <el-button @click="refreshDetail">刷新</el-button>
        <el-button v-if="camera.status !== 'analyzing'" type="success" @click="startAnalysis">开始分析</el-button>
        <el-button v-else type="warning" @click="stopAnalysis">停止分析</el-button>
        <el-button @click="openCaptureSampleDialog">采集样本</el-button>
        <el-button @click="openAnnotationWorkspace()">标注队列</el-button>
        <el-button @click="openCopyDialog">复制 ROI/规则</el-button>
      </div>
    </div>

    <el-row v-if="camera" :gutter="20">
      <el-col :span="24" :lg="14">
        <div class="chart-container">
          <div class="chart-title">最新截图</div>
          <div class="snapshot-box">
            <div v-if="snapshotSrc" class="snapshot-stage">
              <img
                ref="snapshotImage"
                :src="snapshotSrc"
                alt="摄像头截图"
                @load="onSnapshotLoad"
                @mousedown="onDrawMouseDown"
                @mousemove="onDrawMouseMove"
                @mouseup="onDrawMouseUp"
                @mouseleave="onDrawMouseUp"
              >
              <div class="roi-overlay">
                <div
                  v-for="item in overlayRois"
                  :key="item.overlayKey"
                  class="roi-rect"
                  :class="{
                    'roi-rect--abnormal': item.is_abnormal,
                    'roi-rect--selected': selectedRoiId === item.roi_id
                  }"
                  :style="getOverlayStyle(item)"
                  @click.stop="selectRoi(item.roi_id, true)"
                >
                  <span class="roi-rect__label">{{ item.displayName }}</span>
                </div>
                <div
                  v-if="currentRect"
                  class="roi-rect roi-rect--draft"
                  :style="getDraftOverlayStyle(currentRect)"
                />
                <div
                  v-if="digitalDisplayCropOverlay"
                  class="roi-rect roi-rect--digital-display"
                  :style="getDigitalDisplayCropOverlayStyle(digitalDisplayCropOverlay)"
                  @mousedown.stop="startDigitalDisplayCropMove"
                >
                  <span class="roi-rect__label">显示窗</span>
                  <button
                    v-for="handle in digitalDisplayCropHandles"
                    :key="handle.key"
                    type="button"
                    class="roi-resize-handle"
                    :class="`roi-resize-handle--${handle.key}`"
                    :style="handle.style"
                    @mousedown.stop="startDigitalDisplayCropResize(handle.key, $event)"
                  />
                </div>
              </div>
            </div>
            <el-empty v-else :description="snapshotEmptyText" />
          </div>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI 实时结果</div>
          <div v-if="hasRoiResults" class="runtime-sections">
            <div class="runtime-summary-strip">
              <div class="runtime-summary-strip__item">
                <span>异常</span>
                <strong>{{ roiDebugSummary.abnormalCount }}</strong>
              </div>
              <div class="runtime-summary-strip__item">
                <span>规则命中</span>
                <strong>{{ roiDebugSummary.ruleHitCount }}</strong>
              </div>
              <div class="runtime-summary-strip__item">
                <span>质量问题</span>
                <strong>{{ roiDebugSummary.qualityIssueCount }}</strong>
              </div>
            </div>
            <section v-for="section in roiResultSections" :key="section.key" class="runtime-section">
              <div class="runtime-section__title">{{ section.label }}</div>
              <div v-if="section.items.length" class="runtime-list">
                <div
                  v-for="item in section.items"
                  :key="item.roi_id"
                  class="runtime-item"
                  :class="{ 'runtime-item--active': selectedRoiId === item.roi_id }"
                  :data-roi-id="item.roi_id"
                  @click="selectRoi(item.roi_id)"
                >
                  <div class="runtime-head">
                    <div>
                      <div class="runtime-name">{{ getDisplayLabel(item.roi_name || item.roi_id, '未命名区域') }}</div>
                      <div class="runtime-meta">{{ getRoiTypeText(item.roi_type) }}</div>
                    </div>
                    <el-tag size="small" :type="getSeverityTagType(item.severity)">
                      {{ getSeverityText(item.severity) }}
                    </el-tag>
                  </div>
                  <div class="runtime-grid">
                    <div>当前值：{{ formatRoiValue(item) }}</div>
                    <div>阈值：{{ formatThresholdRange(item) }}</div>
                    <div>状态：{{ formatState(item) }}</div>
                    <div>确认帧：{{ formatConfirmation(item) }}</div>
                    <div v-if="item.required_duration_seconds > 0">持续确认：{{ formatDurationConfirmation(item) }}</div>
                    <div>质量：{{ getQualityText(item) }}</div>
                    <div v-if="item.quality_score != null">质量评分：{{ formatQualityScore(item) }}</div>
                    <div>等级：{{ getSeverityText(item.severity) }}</div>
                  </div>
                  <div v-if="getRoiRuntimeHint(item)" class="runtime-diagnostic">
                    {{ getRoiRuntimeHint(item) }}
                  </div>
                  <div v-if="item.rule_name || item.rule_message" class="runtime-rule">
                    <el-tag size="small" :type="getSeverityTagType(item.severity)">
                      {{ item.rule_name || item.rule_id }}
                    </el-tag>
                    <span v-if="item.rule_message">{{ item.rule_message }}</span>
                  </div>
                </div>
              </div>
              <el-empty v-else :description="`暂无${section.label}数据`" />
            </section>
          </div>
          <el-empty v-else :description="roiRuntimeEmptyText" />
        </div>
      </el-col>

      <el-col :span="24" :lg="10">
        <div class="chart-container">
          <div class="chart-title">摄像头信息</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="名称">{{ getDisplayCameraName(camera) }}</el-descriptions-item>
            <el-descriptions-item label="IP">{{ camera.ip || '-' }}</el-descriptions-item>
            <el-descriptions-item label="类型">{{ getCameraTypeText(camera.camera_type) }}</el-descriptions-item>
            <el-descriptions-item label="机房">{{ getDisplayRoomName(camera.room) }}</el-descriptions-item>
            <el-descriptions-item label="机房类型">{{ getRoomTypeLabel(camera.config?.room_type) }}</el-descriptions-item>
            <el-descriptions-item label="风险配置">{{ getRiskProfileLabel(camera.config?.risk_profile) }}</el-descriptions-item>
            <el-descriptions-item label="位置">{{ getDisplayLocationName(camera.location) }}</el-descriptions-item>
            <el-descriptions-item label="RTSP">{{ maskStreamCredential(camera.rtsp_sub || camera.rtsp_url) }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">场景模板</div>
          <el-form :model="sceneForm" label-width="110px" class="scene-form">
            <el-form-item label="场景名称">
              <el-input v-model="sceneForm.scene_name" placeholder="示例：A01 配电柜" />
            </el-form-item>
            <el-form-item label="柜体名称">
              <el-input v-model="sceneForm.cabinet_name" placeholder="示例：1 号柜" />
            </el-form-item>
            <el-form-item label="主要任务">
              <el-select v-model="sceneForm.primary_task" clearable placeholder="选择任务">
                <el-option label="柜体状态" value="cabinet-status" />
                <el-option label="火灾/积水" value="fire-water" />
                <el-option label="仪表读数" value="meter-reading" />
                <el-option label="自定义" value="custom" />
              </el-select>
            </el-form-item>
            <el-form-item label="柜体类型">
              <el-select
                v-model="sceneForm.cabinet_template_category"
                clearable
                placeholder="选择共享 ROI 模板分组"
              >
                <el-option
                  v-for="option in CABINET_TEMPLATE_CATEGORY_OPTIONS"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="备注">
              <el-input
                v-model="sceneForm.scene_notes"
                type="textarea"
                :rows="3"
                placeholder="说明该摄像头重点监控的对象，以及最重要的 ROI 输出。"
              />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="saveSceneTemplate">保存模板</el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">分析统计</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="读取帧数">{{ stats?.frames_read ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="分析帧数">{{ stats?.frames_analyzed ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="触发报警">{{ stats?.alerts_triggered ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="运行时长">{{ formatUptime(stats?.uptime) }}</el-descriptions-item>
            <el-descriptions-item label="模型">{{ stats?.model_loaded ? '已加载' : '未加载' }}</el-descriptions-item>
            <el-descriptions-item label="识别运行状态">
              {{ !stats ? '-' : stats.last_inference_errors?.length ? '识别引擎异常，请检查模型运行状态' : stats.last_inference_warnings?.length ? '模型未覆盖部分任务类别' : stats.last_inference_at ? '最近推理成功' : '等待有效推理' }}
            </el-descriptions-item>
            <el-descriptions-item v-if="stats?.last_inference_warnings?.length" label="不支持的类别">
              {{ stats.last_inference_warnings.join('；') }}
            </el-descriptions-item>
            <el-descriptions-item label="最近推理时间">{{ formatTime(stats?.last_inference_at) }}</el-descriptions-item>
            <el-descriptions-item label="关键模式">{{ stats?.critical_mode ? '开启' : '关闭' }}</el-descriptions-item>
            <el-descriptions-item label="分析间隔">{{ formatInterval(stats?.effective_analyze_interval) }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI 预览</div>
          <el-form label-width="120px">
            <el-form-item label="持续时间(秒)">
              <el-input-number v-model="previewDuration" :min="15" :max="300" :step="15" />
            </el-form-item>
            <el-form-item label="状态">
              <div class="preview-status">
                <el-tag :type="previewState?.preview_active ? 'warning' : 'info'">
                  {{ previewState?.preview_active ? '运行中' : '空闲' }}
                </el-tag>
                <span v-if="previewState?.expires_at" class="preview-status__meta">
                  结束时间 {{ formatTime(previewState.expires_at) }}
                </span>
              </div>
            </el-form-item>
            <el-form-item>
              <el-button type="warning" @click="startPreview">开始预览</el-button>
              <el-button :disabled="!previewState?.preview_active" @click="clearPreview">停止预览</el-button>
            </el-form-item>
          </el-form>

          <div class="debug-summary">
            <div class="debug-summary__item">
              <div class="debug-summary__label">异常 ROI</div>
              <div class="debug-summary__value">{{ roiDebugSummary.abnormalCount }}</div>
            </div>
            <div class="debug-summary__item">
              <div class="debug-summary__label">告警 / 严重</div>
              <div class="debug-summary__value">{{ roiDebugSummary.warningCount }} / {{ roiDebugSummary.criticalCount }}</div>
            </div>
            <div class="debug-summary__item">
              <div class="debug-summary__label">质量问题</div>
              <div class="debug-summary__value">{{ roiDebugSummary.qualityIssueCount }}</div>
            </div>
          </div>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">可靠性配置</div>
          <el-form :model="reliabilityConfig" label-width="140px">
            <el-form-item label="关键模式">
              <el-switch v-model="reliabilityConfig.critical_mode" />
            </el-form-item>
            <el-form-item label="报警延迟(秒)">
              <el-input-number v-model="reliabilityConfig.target_alarm_latency_seconds" :min="1" :max="10" :step="0.5" />
            </el-form-item>
            <el-form-item label="火灾确认帧">
              <el-input-number v-model="reliabilityConfig.fire_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="火灾窗口帧">
              <el-input-number v-model="reliabilityConfig.fire_confirmation_window" :min="3" :max="20" />
            </el-form-item>
            <el-form-item label="烟雾确认帧">
              <el-input-number v-model="reliabilityConfig.smoke_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="烟雾窗口帧">
              <el-input-number v-model="reliabilityConfig.smoke_confirmation_window" :min="3" :max="20" />
            </el-form-item>
            <el-form-item label="积水确认帧">
              <el-input-number v-model="reliabilityConfig.water_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="积水持续秒数">
              <el-input-number v-model="reliabilityConfig.water_required_duration_seconds" :min="5" :max="10" :step="1" />
            </el-form-item>
            <el-form-item label="入侵确认帧">
              <el-input-number v-model="reliabilityConfig.intrusion_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="指示灯确认帧">
              <el-input-number v-model="reliabilityConfig.indicator_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="仪表确认帧">
              <el-input-number v-model="reliabilityConfig.meter_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="恢复确认帧">
              <el-input-number v-model="reliabilityConfig.recovery_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="火灾恢复帧">
              <el-input-number v-model="reliabilityConfig.fire_recovery_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="烟雾恢复帧">
              <el-input-number v-model="reliabilityConfig.smoke_recovery_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="积水恢复帧">
              <el-input-number v-model="reliabilityConfig.water_recovery_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="指示灯恢复帧">
              <el-input-number v-model="reliabilityConfig.indicator_recovery_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="火焰扩张比例">
              <el-input-number v-model="reliabilityConfig.fire_expansion_ratio" :min="0" :max="1" :step="0.01" :precision="2" />
            </el-form-item>
            <el-form-item label="烟雾形态变化">
              <el-input-number v-model="reliabilityConfig.smoke_temporal_change_ratio" :min="0" :max="1" :step="0.01" :precision="2" />
            </el-form-item>
            <el-form-item label="ROI 诊断">
              <el-switch v-model="reliabilityConfig.enable_roi_diagnostics" />
            </el-form-item>
            <el-form-item label="火灾最小面积">
              <el-input-number v-model="reliabilityConfig.fire_min_area_ratio" :min="0" :max="1" :step="0.001" :precision="3" />
            </el-form-item>
            <el-form-item label="烟雾最小面积">
              <el-input-number v-model="reliabilityConfig.smoke_min_area_ratio" :min="0" :max="1" :step="0.001" :precision="3" />
            </el-form-item>
            <el-form-item label="Fire/smoke day-night thresholds (JSON)">
              <el-input
                v-model="fireSmokeProfileText"
                type="textarea"
                :rows="7"
                placeholder="{&quot;enabled&quot;:true,&quot;night_brightness_threshold&quot;:80,&quot;day&quot;:{&quot;fire_confidence_threshold&quot;:0.72},&quot;night&quot;:{&quot;fire_confidence_threshold&quot;:0.82}}"
              />
            </el-form-item>
            <el-form-item label="偏暗阈值">
              <el-input-number v-model="reliabilityConfig.roi_dark_threshold" :min="0" :max="255" />
            </el-form-item>
            <el-form-item label="偏亮阈值">
              <el-input-number v-model="reliabilityConfig.roi_bright_threshold" :min="0" :max="255" />
            </el-form-item>
            <el-form-item label="模糊阈值">
              <el-input-number v-model="reliabilityConfig.roi_blur_threshold" :min="0" :max="500" :step="5" />
            </el-form-item>
            <el-form-item label="建议重新标定帧数">
              <el-input-number v-model="reliabilityConfig.roi_quality_failure_frames" :min="1" :max="30" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="saveReliabilityConfig">保存配置</el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI 配置</div>

          <div v-if="waterAcceptanceRemediation.hasTarget" class="remediation-banner">
            <div class="remediation-banner__title">积水整改目标</div>
            <div class="remediation-banner__meta">
              <span v-if="waterAcceptanceRemediation.room">机房 {{ waterAcceptanceRemediation.room }}</span>
              <span v-if="waterAcceptanceRemediation.roiId"> | ROI {{ waterAcceptanceRemediation.roiId }}</span>
              <span v-if="waterAcceptanceRemediation.issueCode"> | {{ getWaterAcceptanceRemediationIssueText(waterAcceptanceRemediation.issueCode) }}</span>
            </div>
          </div>

          <div v-if="remediationCompletionNotice?.resolved" class="remediation-completion">
            <div>
              <div class="remediation-completion__title">
                {{ remediationCompletionNotice.roomCleared ? '机房整改已完成' : '整改状态已更新' }}
              </div>
              <div class="remediation-completion__meta">
                <span v-if="remediationCompletionNotice.roomCleared">
                  本机房所有整改目标已清除，请打开机房汇总或已保存报告完成闭环。
                </span>
                <span v-else-if="remediationCompletionNotice.remainingCount > 0">
                  当前目标已清除，机房内还剩 {{ remediationCompletionNotice.remainingCount }} 个整改目标。
                </span>
                <span v-else>
                  当前目标已清除，机房内无剩余整改目标。
                </span>
              </div>
            </div>
            <div class="remediation-completion__actions">
              <el-button
                v-if="remediationCompletionNotice.nextTarget"
                size="small"
                type="success"
                @click="openWaterAcceptanceQueueTarget(remediationCompletionNotice.nextTarget)"
              >
                打开下一个
              </el-button>
              <el-button
                v-if="remediationCompletionNotice.roomCleared"
                size="small"
                type="success"
                plain
                @click="openWaterAcceptanceRoomCloseout('summary')"
              >
                验收汇总
              </el-button>
              <el-button
                v-if="remediationCompletionNotice.roomCleared"
                size="small"
                plain
                @click="openWaterAcceptanceRoomCloseout('history')"
              >
                已保存报告
              </el-button>
              <el-button size="small" plain @click="openWaterAcceptanceRoomScope">机房摄像头</el-button>
              <el-button size="small" @click="clearWaterAcceptanceRemediationCompletionNotice">关闭提示</el-button>
            </div>
          </div>

          <div v-if="waterAcceptanceRemediationQueue.hasQueue && !remediationCompletionNotice?.resolved" class="remediation-queue">
            <div>
              <div class="remediation-queue__title">机房整改队列</div>
              <div class="remediation-queue__meta">
                {{ waterAcceptanceRemediationQueue.room || waterAcceptanceRemediation.room }}
                | {{ waterAcceptanceRemediationQueue.currentIndex >= 0 ? waterAcceptanceRemediationQueue.currentIndex + 1 : '-' }}/{{ waterAcceptanceRemediationQueue.total }}
              </div>
            </div>
            <div class="remediation-queue__actions">
              <el-button size="small" plain @click="openWaterAcceptanceRoomScope">机房摄像头</el-button>
              <el-button
                size="small"
                :disabled="!waterAcceptanceRemediationQueue.previousTarget"
                @click="openWaterAcceptanceQueueTarget(waterAcceptanceRemediationQueue.previousTarget)"
              >
                上一个
              </el-button>
              <el-button
                size="small"
                type="primary"
                :disabled="!waterAcceptanceRemediationQueue.nextTarget"
                @click="openWaterAcceptanceQueueTarget(waterAcceptanceRemediationQueue.nextTarget)"
              >
                下一个
              </el-button>
            </div>
          </div>

          <div class="roi-toolbar">
            <div class="roi-toolbar__toggles">
              <el-switch v-model="drawMode" active-text="画框模式" inactive-text="关闭画框" />
              <el-switch v-model="showAllRois" active-text="显示全部" inactive-text="当前类型" />
            </div>
            <el-radio-group v-model="roiType" size="small">
              <el-radio-button value="indicator">指示灯</el-radio-button>
              <el-radio-button value="meter">仪表</el-radio-button>
              <el-radio-button value="switch">开关</el-radio-button>
              <el-radio-button value="water_leak">积水</el-radio-button>
            </el-radio-group>
            <div class="cabinet-template-toolbar">
              <el-button size="small" plain @click="applyCabinetTemplate('generic_control')">通用控制柜</el-button>
              <el-button size="small" plain @click="applyCabinetTemplate('power_distribution')">配电柜</el-button>
              <el-button size="small" plain @click="applyCabinetTemplate('pump_control')">水泵控制柜</el-button>
              <el-button size="small" plain @click="applyCabinetTemplate('fire_pump_room')">消防泵房</el-button>
              <el-button size="small" plain @click="applyCabinetTemplate('fan_control')">风机/空调柜</el-button>
              <el-button size="small" plain @click="applyCabinetTemplate('elevator_machine_room')">电梯机房</el-button>
            </div>
            <div class="custom-template-toolbar">
              <el-select
                v-model="toolbarMeterPointerArchetype"
                size="small"
                placeholder="仪表表型模板"
              >
                <el-option
                  v-for="option in meterPointerArchetypeOptions"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
              <el-button
                size="small"
                plain
                :disabled="!selectedRoiDraft || selectedRoiKind !== 'meter' || selectedRoiDraft.meter_type === 'digital'"
                @click="applyToolbarMeterPointerArchetype"
              >
                应用到当前仪表
              </el-button>
              <el-button size="small" plain @click="openMeterPointerArchetypeTemplateDialog">
                查看模板 JSON
              </el-button>
              <el-button size="small" plain @click="copyMeterPointerArchetypeTemplateJson">
                复制模板 JSON
              </el-button>
              <el-input
                v-model="customCabinetTemplateName"
                size="small"
                placeholder="模板名称"
              />
              <el-button size="small" type="primary" plain @click="saveCurrentCabinetTemplate">保存 ROI 模板</el-button>
              <el-select
                v-model="selectedCustomCabinetTemplateId"
                aria-label="自定义柜型模板"
                size="small"
                clearable
                placeholder="自定义模板"
              >
                <el-option
                  v-for="template in filteredCustomCabinetTemplates"
                  :key="template.id"
                  :label="formatCabinetTemplateLabel(template)"
                  :value="template.id"
                />
              </el-select>
              <el-button
                size="small"
                plain
                :disabled="!selectedCustomCabinetTemplate"
                @click="applySelectedCustomCabinetTemplate"
              >
                应用自定义
              </el-button>
              <el-button
                size="small"
                plain
                type="danger"
                :disabled="!selectedCustomCabinetTemplate"
                @click="deleteSelectedCustomCabinetTemplate"
              >
                删除自定义
              </el-button>
              <el-button
                size="small"
                plain
                :disabled="customCabinetTemplates.length === 0"
                @click="openExportCustomCabinetTemplateDialog"
              >
                导出自定义
              </el-button>
              <el-button size="small" plain @click="openImportCustomCabinetTemplateDialog">
                导入自定义
              </el-button>
              <el-button size="small" type="primary" plain @click="openCopilotDialog">
                AI Copilot
              </el-button>
              <el-button
                size="small"
                plain
                :loading="customCabinetSharedLoading"
                @click="syncSharedCabinetTemplates"
              >
                同步共享
              </el-button>
              <el-button
                size="small"
                plain
                type="success"
                :loading="customCabinetSharedSaving"
                :disabled="!canSaveSharedCabinetTemplate"
                @click="saveCustomCabinetTemplateToSharedLibrary"
              >
                保存共享
              </el-button>
              <el-button
                size="small"
                plain
                :loading="customCabinetSharedUpdating"
                :disabled="!selectedCustomCabinetTemplate"
                @click="renameSharedCabinetTemplate"
              >
                更新共享资料
              </el-button>
              <el-button
                size="small"
                plain
                type="danger"
                :loading="customCabinetSharedDeleting"
                :disabled="!selectedCustomCabinetTemplate"
                @click="deleteSharedCabinetTemplate"
              >
                删除共享
              </el-button>
            </div>
          </div>

          <div class="cabinet-identity-panel">
            <strong>柜型资料与检索</strong>
            <el-input v-model="cabinetTemplateQuery" size="small" clearable placeholder="检索名称、厂家、型号、版本或项目；同步共享时也使用此条件" />
            <div class="cabinet-identity-panel__fields">
              <el-input v-model="cabinetIdentity.manufacturer" size="small" maxlength="200" placeholder="控制柜厂家" aria-label="控制柜厂家" />
              <el-input v-model="cabinetIdentity.model" size="small" maxlength="200" placeholder="控制柜型号" aria-label="控制柜型号" />
              <el-input v-model="cabinetIdentity.layout_version" size="small" maxlength="200" placeholder="面板布局版本" aria-label="面板布局版本" />
              <el-input v-model="cabinetIdentity.template_version" size="small" maxlength="200" placeholder="模板版本，如 1.0" aria-label="模板版本" />
              <el-input v-model="cabinetIdentity.project_scope" size="small" maxlength="200" placeholder="适用项目，如通用或某小区" aria-label="适用项目" />
              <el-select v-model="cabinetIdentity.room_type" size="small" clearable placeholder="适用设备房">
                <el-option v-for="room in cabinetIdentityRoomOptions" :key="room.value" :label="room.label" :value="room.value" />
              </el-select>
            </div>
            <p>同一型号存在不同面板时，请分别保存布局版本。复用后逐点核对位置、灯义、表型、量程与规则。</p>
            <p v-if="cabinetBindingsChanged">模板来源记录待保存，将随“保存 ROI”一起保存。</p>
          </div>

          <CabinetVerificationSummary
            :camera-id="String(route.params.id)"
            :saved-revision="camera?.updated_at || ''"
            :refresh-key="verificationRefreshKey"
            @select-point="openVerificationPoint"
          />

          <div v-if="templateCalibrationChecklist" class="template-calibration-panel">
            <div class="template-calibration-panel__head">
              <div>
                <div class="template-calibration-panel__title">
                  模板参数预览
                </div>
                <div class="template-calibration-panel__meta">
                  {{ templateCalibrationChecklist.template_name }}
                </div>
              </div>
              <el-tag :type="getTemplateCalibrationStatusType(templateCalibrationChecklist.status)">
                {{ getTemplateCalibrationStatusText(templateCalibrationChecklist.status) }}
              </el-tag>
            </div>

            <div class="template-calibration-panel__stats">
              <div>
                <span>通过</span>
                <strong>{{ templateCalibrationChecklist.counts.passed }}</strong>
              </div>
              <div>
                <span>等待</span>
                <strong>{{ templateCalibrationChecklist.counts.waiting }}</strong>
              </div>
              <div>
                <span>规则命中</span>
                <strong>{{ templateCalibrationChecklist.counts.ruleHits }}</strong>
              </div>
              <div>
                <span>质量/不可读</span>
                <strong>{{ templateCalibrationChecklist.counts.qualityIssues }}</strong>
              </div>
              <div>
                <span>配置</span>
                <strong>{{ templateCalibrationChecklist.counts.configIssues }}</strong>
              </div>
            </div>

            <div class="template-calibration-panel__actions">
              <div
                class="template-calibration-panel__save-state"
                :class="`template-calibration-panel__save-state--${templateCalibrationSaveState.status}`"
              >
                {{ templateCalibrationSaveState.message }}
              </div>
              <div class="template-calibration-panel__buttons">
                <el-button size="small" type="warning" @click="startTemplateCalibrationPreview">
                  开始预览
                </el-button>
                <el-button
                  size="small"
                  type="primary"
                  :loading="templateCalibrationSaving"
                  :disabled="!templateCalibrationSaveState.canSave"
                  @click="saveTemplateCalibrationRois"
                >
                  {{ templateCalibrationSaveState.buttonText }}
                </el-button>
                <el-button size="small" plain @click="dismissTemplateCalibration">
                  关闭
                </el-button>
              </div>
            </div>

            <div class="template-calibration-list">
              <div
                v-for="row in templateCalibrationChecklist.rows"
                :key="row.roi_id"
                class="template-calibration-row"
                :class="`template-calibration-row--${row.status}`"
                @click="selectRoi(row.roi_id, true)"
              >
                <div>
                  <div class="template-calibration-row__name">{{ row.roi_name || row.roi_id }}</div>
                  <div class="template-calibration-row__meta">{{ getRoiTypeText(row.roi_type) }}</div>
                </div>
                <el-tag size="small" :type="getTemplateCalibrationRowType(row.status, row.severity)">
                  {{ row.status_text }}
                </el-tag>
                <div class="template-calibration-row__detail">{{ row.detail }}</div>
              </div>
            </div>
          </div>

          <div v-if="cabinetAlarmRuleCoverage.counts.total > 0" class="alarm-rule-coverage-panel">
            <div class="alarm-rule-coverage-panel__head">
              <div>
                <div class="alarm-rule-coverage-panel__title">报警规则覆盖</div>
                <div class="alarm-rule-coverage-panel__meta">{{ cabinetAlarmRuleCoverage.message }}</div>
              </div>
              <el-tag :type="getAlarmRuleCoverageStatusType(cabinetAlarmRuleCoverage.status)">
                {{ getAlarmRuleCoverageStatusText(cabinetAlarmRuleCoverage.status) }}
              </el-tag>
            </div>

            <div class="alarm-rule-coverage-panel__stats">
              <div>
                <span>已覆盖</span>
                <strong>{{ cabinetAlarmRuleCoverage.counts.covered }}</strong>
              </div>
              <div>
                <span>缺失</span>
                <strong>{{ cabinetAlarmRuleCoverage.counts.missing }}</strong>
              </div>
              <div>
                <span>无效</span>
                <strong>{{ cabinetAlarmRuleCoverage.counts.invalid }}</strong>
              </div>
              <div>
                <span>启用规则</span>
                <strong>{{ cabinetAlarmRuleCoverage.counts.enabledRules }}</strong>
              </div>
            </div>

            <div class="alarm-rule-coverage-panel__actions">
              <el-button
                size="small"
                type="success"
                plain
                :disabled="!canApplySelectedTemplateRules"
                @click="applySelectedTemplateAlarmRules"
              >
                应用所选模板规则
              </el-button>
              <el-button
                size="small"
                type="primary"
                plain
                :disabled="!cabinetAlarmRuleCoverage.actions.canApplyRecommended"
                @click="applyRecommendedRulesToMissingRois"
              >
                为缺失项应用推荐规则
              </el-button>
            </div>

            <div class="alarm-rule-coverage-list">
              <div
                v-for="row in cabinetAlarmRuleCoverage.rows"
                :key="`${row.roi_type}-${row.roi_id}`"
                class="alarm-rule-coverage-row"
                :class="`alarm-rule-coverage-row--${row.status}`"
                @click="selectRoi(row.roi_id, true)"
              >
                <div>
                  <div class="alarm-rule-coverage-row__name">{{ row.roi_name || row.roi_id }}</div>
                  <div class="alarm-rule-coverage-row__meta">
                    {{ getRoiTypeText(row.roi_type) }} / {{ row.enabled_rule_count }} 条启用规则
                  </div>
                </div>
                <el-tag size="small" :type="getAlarmRuleCoverageRowType(row.status)">
                  {{ row.status_text }}
                </el-tag>
                <div class="alarm-rule-coverage-row__detail">{{ row.detail }}</div>
              </div>
            </div>
          </div>

          <div class="roi-list">
            <div v-if="activeRois.length === 0" class="roi-empty">{{ roiListEmptyText }}</div>
            <div
              v-for="(roi, index) in activeRois"
              :key="roi.id || roi.list_key || `${roiType}-${index}`"
              class="roi-item"
              :class="{ 'roi-item--active': selectedRoiId === roi.id }"
              @click="selectRoi(roi.id || roi.list_key || `${roiType}-${index}`)"
            >
              <div>
                <div class="roi-name">{{ roi.name || `ROI ${index + 1}` }}</div>
                <div v-if="showAllRois" class="roi-kind">{{ getRoiTypeText(roi.roi_type) }}</div>
                <div class="roi-coord">
                  x:{{ Math.round(roi.x) }} y:{{ Math.round(roi.y) }} w:{{ Math.round(roi.width) }} h:{{ Math.round(roi.height) }}
                </div>
              </div>
              <div class="roi-item__actions">
                <el-tag
                  v-if="getRoiRuntime(roi.id)?.severity"
                  size="small"
                  :type="getSeverityTagType(getRoiRuntime(roi.id)?.severity)"
                >
                  {{ getSeverityText(getRoiRuntime(roi.id)?.severity) }}
                </el-tag>
                <el-button text type="danger" size="small" @click.stop="removeRoi(roi.id || roi.list_key)">删除</el-button>
              </div>
            </div>
          </div>

          <div v-if="selectedRoiDraft" class="roi-editor">
            <div class="roi-editor__title">ROI 设置</div>
            <div class="roi-wizard-steps">
              <div
                v-for="step in selectedRoiWizardSteps"
                :key="step.key"
                class="roi-wizard-step"
                :class="`roi-wizard-step--${step.status}`"
                :title="step.detail"
              >
                <span class="roi-wizard-step__dot" />
                <span class="roi-wizard-step__title">{{ step.title }}</span>
                <span class="roi-wizard-step__status">{{ getRoiWizardStatusText(step.status) }}</span>
              </div>
            </div>
            <div class="roi-calibration-summary">
              <div class="roi-calibration-summary__main">
                <el-tag size="small" :type="selectedRoiCalibrationSummary.tagType">
                  {{ selectedRoiCalibrationSummary.title }}
                </el-tag>
                <span>{{ selectedRoiCalibrationSummary.detail }}</span>
              </div>
              <el-button size="small" :disabled="totalRoiCount <= 0" @click="startPreview">预览</el-button>
            </div>
            <div class="field-calibration-panel">
              <div class="field-calibration-panel__head">
                <div>
                  <div class="field-calibration-panel__title">现场校准模式</div>
                  <div class="field-calibration-panel__meta">{{ selectedRoiFieldCalibrationHint }}</div>
                </div>
                <el-tag size="small" :type="selectedRoiFieldCalibrationChecklist.ok ? 'success' : 'warning'">
                  {{ selectedRoiFieldCalibrationChecklist.ok ? '可应用' : '待补全' }}
                </el-tag>
              </div>
              <div class="field-calibration-panel__chips">
                <el-tag
                  v-for="item in selectedRoiFieldCalibrationChecklist.items"
                  :key="item.key"
                  size="small"
                  :type="item.ok ? 'success' : 'info'"
                >
                  {{ item.label }}
                </el-tag>
              </div>
              <el-form :model="selectedRoiFieldCalibrationDraft" label-width="96px" size="small" class="field-calibration-panel__form">
                <el-form-item label="名称">
                  <el-input v-model="selectedRoiFieldCalibrationDraft.name" placeholder="校准后名称" />
                </el-form-item>
                <template v-if="selectedRoiKind === 'indicator'">
                  <el-form-item label="信号角色">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.signalRole">
                      <el-option label="运行" value="run" />
                      <el-option label="故障" value="fault" />
                      <el-option label="现场自定义含义" value="custom" />
                    </el-select>
                  </el-form-item>
                  <template v-if="selectedRoiFieldCalibrationDraft.signalRole === 'custom'">
                    <el-form-item label="亮时含义"><el-input v-model="selectedRoiFieldCalibrationDraft.onMeaning" /></el-form-item>
                    <el-form-item label="灭时含义"><el-input v-model="selectedRoiFieldCalibrationDraft.offMeaning" /></el-form-item>
                    <el-form-item label="闪烁含义"><el-input v-model="selectedRoiFieldCalibrationDraft.blinkMeaning" /></el-form-item>
                  </template>
                  <el-form-item label="主颜色">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.activeColor">
                      <el-option label="绿色" value="green" />
                      <el-option label="红色" value="red" />
                      <el-option label="黄色" value="yellow" />
                      <el-option label="蓝色" value="blue" />
                      <el-option label="白色" value="white" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="正常状态">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.normalState">
                      <el-option label="亮" value="on" />
                      <el-option label="灭" value="off" />
                      <el-option label="闪烁" value="blink" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="亮度下限">
                    <el-input-number v-model="selectedRoiFieldCalibrationDraft.brightnessMin" :min="0" :max="255" />
                  </el-form-item>
                </template>
                <template v-else-if="selectedRoiKind === 'meter'">
                  <el-form-item label="仪表类型">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.meterForm">
                      <el-option label="指针表" value="analog" />
                      <el-option label="数字表" value="digital" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="单位">
                    <el-input v-model="selectedRoiFieldCalibrationDraft.unit" placeholder="A / V / MPa" />
                  </el-form-item>
                  <el-form-item label="量程下限">
                    <el-input-number v-model="selectedRoiFieldCalibrationDraft.scaleMin" />
                  </el-form-item>
                  <el-form-item label="量程上限">
                    <el-input-number v-model="selectedRoiFieldCalibrationDraft.scaleMax" />
                  </el-form-item>
                  <el-form-item label="正常范围">
                    <div class="field-calibration-panel__inline">
                      <el-input-number v-model="selectedRoiFieldCalibrationDraft.normalMin" />
                      <el-input-number v-model="selectedRoiFieldCalibrationDraft.normalMax" />
                    </div>
                  </el-form-item>
                  <el-form-item label="报警范围">
                    <div class="field-calibration-panel__inline">
                      <el-input-number v-model="selectedRoiFieldCalibrationDraft.alarmLow" />
                      <el-input-number v-model="selectedRoiFieldCalibrationDraft.alarmHigh" />
                    </div>
                  </el-form-item>
                  <el-form-item label="显示精度">
                    <el-input-number v-model="selectedRoiFieldCalibrationDraft.displayPrecision" :min="0" :max="3" />
                  </el-form-item>
                  <template v-if="selectedRoiFieldCalibrationDraft.meterForm === 'analog'">
                    <el-form-item label="角度下限">
                      <el-input-number v-model="selectedRoiFieldCalibrationDraft.angleMin" :min="0" :max="359" />
                    </el-form-item>
                    <el-form-item label="角度上限">
                      <el-input-number v-model="selectedRoiFieldCalibrationDraft.angleMax" :min="0" :max="359" />
                    </el-form-item>
                  </template>
                  <el-form-item v-if="selectedRoiFieldCalibrationDraft.meterForm === 'analog'" label="表针模板">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.pointerProfile">
                      <el-option label="通用远端指针" value="legacy_farthest_point" />
                      <el-option label="圆形压力表" value="round_pressure" />
                      <el-option label="圆形真空表" value="round_vacuum" />
                      <el-option label="方形电压表" value="square_panel_voltage" />
                      <el-option label="方形电流表" value="square_panel_current" />
                    </el-select>
                  </el-form-item>
                  <el-form-item v-else label="OCR 后端">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.digitalBackend">
                      <el-option label="OpenCV 数字识别" value="opencv_digit" />
                      <el-option label="红色数码管" value="red_led_segment_field_v2" />
                      <el-option label="绿色数码管" value="green_led_segment_field_v2" />
                      <el-option label="红色字符窗" value="red_led_char_window_field_v1" />
                    </el-select>
                  </el-form-item>
                  <el-form-item v-if="selectedRoiFieldCalibrationDraft.meterForm === 'digital'" label="必须有小数点">
                    <el-switch v-model="selectedRoiFieldCalibrationDraft.requireDecimalPoint" />
                  </el-form-item>
                </template>
                <template v-else-if="selectedRoiKind === 'switch'">
                  <el-form-item label="档位预设">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.statePreset">
                      <el-option label="自动 / 手动 / 停止" value="auto_manual_stop" />
                      <el-option label="自动 / 手动" value="auto_manual" />
                      <el-option label="开 / 关" value="open_close" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="正常档位">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.normalState" clearable>
                      <el-option label="自动" value="auto" />
                      <el-option label="手动" value="manual" />
                      <el-option label="停止" value="stop" />
                      <el-option label="开" value="open" />
                      <el-option label="关" value="close" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="现场标签">
                    <el-input v-model="selectedRoiFieldCalibrationDraft.labelHint" placeholder="示例：自动 / 手动" />
                  </el-form-item>
                </template>
                <template v-else>
                  <el-form-item label="差异阈值">
                    <el-input-number v-model="selectedRoiFieldCalibrationDraft.diffThreshold" :min="1" :max="255" />
                  </el-form-item>
                  <el-form-item label="变化比例">
                    <el-input-number
                      v-model="selectedRoiFieldCalibrationDraft.changeRatioThreshold"
                      :min="0.01"
                      :max="1"
                      :step="0.01"
                      :precision="2"
                    />
                  </el-form-item>
                  <el-form-item label="报警等级">
                    <el-select v-model="selectedRoiFieldCalibrationDraft.alarmSeverity">
                      <el-option label="提示" value="info" />
                      <el-option label="告警" value="warning" />
                      <el-option label="严重" value="critical" />
                    </el-select>
                  </el-form-item>
                </template>
                <el-form-item class="roi-editor__full" label="操作">
                  <div class="roi-preset-toolbar">
                    <el-button size="small" plain @click="syncSelectedRoiFieldCalibrationDraft">读取当前 ROI</el-button>
                    <el-button
                      size="small"
                      type="primary"
                      :disabled="!selectedRoiFieldCalibrationChecklist.ok"
                      @click="applySelectedRoiFieldCalibrationDraft"
                    >
                      应用到当前草稿
                    </el-button>
                  </div>
                </el-form-item>
              </el-form>
            </div>
            <RoiPointVerification
              v-if="selectedRoiDraft && ['indicator', 'meter'].includes(selectedRoiKind)"
              :camera-id="String(route.params.id)"
              :kind="selectedRoiKind"
              :meter-type="selectedRoiDraft.meter_type || 'analog'"
              :roi-id="selectedRoiDraft.id"
              :saved-revision="camera?.updated_at || ''"
              :unsaved-changes="selectedPointHasUnsavedChanges || roiSaving"
              @calibration-draft="applyPointCalibrationDraft"
              @changed="verificationRefreshKey++"
            />
            <div v-if="selectedRoiValidationIssues.length" class="roi-validation-list">
              <div
                v-for="issue in selectedRoiValidationIssues"
                :key="`${issue.field}-${issue.message_en}`"
                class="roi-validation-list__item"
              >
                {{ issue.message_en || issue.message }}
              </div>
            </div>
            <el-form :model="selectedRoiDraft" label-width="110px" size="small">
              <div class="roi-editor__grid">
                <el-form-item label="名称">
                  <el-input v-model="selectedRoiDraft.name" />
                </el-form-item>
                <el-form-item label="启用">
                  <el-switch v-model="selectedRoiDraft.enabled" />
                </el-form-item>
                <el-form-item label="X">
                  <el-input-number v-model="selectedRoiDraft.x" :min="0" />
                </el-form-item>
                <el-form-item label="Y">
                  <el-input-number v-model="selectedRoiDraft.y" :min="0" />
                </el-form-item>
                <el-form-item label="宽度">
                  <el-input-number v-model="selectedRoiDraft.width" :min="1" />
                </el-form-item>
                <el-form-item label="高度">
                  <el-input-number v-model="selectedRoiDraft.height" :min="1" />
                </el-form-item>

                <template v-if="selectedRoiKind === 'indicator'">
                  <el-form-item label="现场预设" class="roi-editor__full">
                    <div class="roi-preset-toolbar">
                      <el-button size="small" @click="applyIndicatorPreset('running')">运行</el-button>
                      <el-button size="small" @click="applyIndicatorPreset('fault')">故障</el-button>
                      <el-button size="small" @click="applyIndicatorPreset('power')">电源</el-button>
                      <el-button size="small" @click="applyIndicatorPreset('alarm')">报警</el-button>
                    </div>
                  </el-form-item>
                  <el-form-item label="亮灯含义">
                    <el-input v-model="selectedRoiDraft.on_meaning" placeholder="示例：运行" />
                  </el-form-item>
                  <el-form-item label="灭灯含义">
                    <el-input v-model="selectedRoiDraft.off_meaning" placeholder="示例：停止 / 失电" />
                  </el-form-item>
                  <el-form-item label="闪烁含义">
                    <el-input v-model="selectedRoiDraft.blink_meaning" placeholder="示例：报警中" />
                  </el-form-item>
                  <el-form-item label="正常状态">
                    <el-select v-model="selectedRoiDraft.normal_state" clearable placeholder="选择正常状态">
                      <el-option label="亮" value="on" />
                      <el-option label="灭" value="off" />
                      <el-option label="闪烁" value="blink" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="亮度下限">
                    <el-input-number v-model="selectedRoiDraft.brightness_min" :min="0" :max="255" />
                  </el-form-item>
                  <el-form-item label="最小宽度(px)">
                    <el-input-number v-model="selectedRoiDraft.min_roi_width_px" :min="0" />
                  </el-form-item>
                  <el-form-item label="最小高度(px)">
                    <el-input-number v-model="selectedRoiDraft.min_roi_height_px" :min="0" />
                  </el-form-item>
                  <el-form-item label="要求近景机位">
                    <el-switch v-model="selectedRoiDraft.closeup_required" />
                  </el-form-item>
                  <el-form-item v-if="selectedRoiDraft.closeup_required" label="近景摄像机ID">
                    <el-input v-model="selectedRoiDraft.dedicated_closeup_camera_id" placeholder="填写固定近景摄像机 ID" />
                  </el-form-item>
                  <el-form-item label="报警等级">
                    <el-select v-model="selectedRoiDraft.alarm_severity" placeholder="选择等级">
                      <el-option label="提示" value="info" />
                      <el-option label="告警" value="warning" />
                      <el-option label="严重" value="critical" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="阈值下限">
                    <el-input-number v-model="selectedRoiDraft.threshold_min" />
                  </el-form-item>
                  <el-form-item label="阈值上限">
                    <el-input-number v-model="selectedRoiDraft.threshold_max" />
                  </el-form-item>
                </template>

                <template v-else-if="selectedRoiKind === 'meter'">
                  <el-form-item label="仪表预设" class="roi-editor__full">
                    <div class="roi-preset-toolbar">
                      <el-button size="small" @click="applyMeterPreset('current')">电流</el-button>
                      <el-button size="small" @click="applyMeterPreset('voltage')">电压</el-button>
                      <el-button size="small" @click="applyMeterPreset('pressure')">压力</el-button>
                      <el-button size="small" @click="applyMeterPreset('temperature')">温度</el-button>
                    </div>
                  </el-form-item>
                  <el-form-item label="仪表类型">
                    <el-select v-model="selectedRoiDraft.meter_type">
                      <el-option label="指针表" value="analog" />
                      <el-option label="数字表" value="digital" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="单位">
                    <el-input v-model="selectedRoiDraft.unit" placeholder="A / V / MPa" />
                  </el-form-item>
                  <template v-if="selectedRoiDraft.meter_type !== 'digital'">
                    <el-form-item label="量程下限">
                      <el-input-number v-model="selectedRoiDraft.scale_min" />
                    </el-form-item>
                    <el-form-item label="量程上限">
                      <el-input-number v-model="selectedRoiDraft.scale_max" />
                    </el-form-item>
                    <el-form-item label="中心 X">
                      <el-input-number v-model="selectedRoiDraft.center_x" :min="0" />
                    </el-form-item>
                    <el-form-item label="中心 Y">
                      <el-input-number v-model="selectedRoiDraft.center_y" :min="0" />
                    </el-form-item>
                    <el-form-item label="角度下限">
                      <el-input-number v-model="selectedRoiDraft.angle_min" />
                    </el-form-item>
                    <el-form-item label="角度上限">
                      <el-input-number v-model="selectedRoiDraft.angle_max" />
                    </el-form-item>
                    <el-form-item label="刻度生成">
                      <el-switch v-model="selectedRoiDraft.scale_calibration_enabled" />
                    </el-form-item>
                    <el-form-item label="超出标定区间">
                      <el-select v-model="selectedRoiDraft.angle_calibration_outside_policy">
                        <el-option label="不可判读（实测标定推荐）" value="unavailable" />
                        <el-option label="按标定边界值（原有方式）" value="clamp" />
                      </el-select>
                    </el-form-item>
                    <el-form-item v-if="selectedRoiDraft.angle_calibration_points?.length" label="已配置标定点" class="roi-editor__full">
                      <div class="baseline-actions__hint">{{ selectedRoiDraft.angle_calibration_points.map(point => `${Number(point.angle).toFixed(2)}° → ${point.value}`).join('；') }}</div>
                    </el-form-item>
                    <template v-if="selectedRoiDraft.scale_calibration_enabled">
                      <el-form-item label="生成模式">
                        <el-select v-model="selectedRoiDraft.scale_calibration_mode">
                          <el-option label="按大格生成" value="major" />
                          <el-option label="按小格生成" value="minor" />
                        </el-select>
                      </el-form-item>
                      <el-form-item label="大格数">
                        <el-input-number v-model="selectedRoiDraft.scale_major_divisions" :min="0" />
                      </el-form-item>
                      <el-form-item label="每大格小格数">
                        <el-input-number v-model="selectedRoiDraft.scale_minor_per_major" :min="0" />
                      </el-form-item>
                      <el-form-item label="每大格值">
                        <el-input-number v-model="selectedRoiDraft.scale_value_per_major" :step="0.1" />
                      </el-form-item>
                      <el-form-item label="刻度预估" class="roi-editor__full">
                        <div class="meter-pointer-guide">
                          <div class="meter-pointer-guide__grid">
                            <div>预计满量程：{{ analogScaleCalibrationSummary.predictedScaleMax }}</div>
                            <div>总小格数：{{ analogScaleCalibrationSummary.totalMinorDivisions }}</div>
                            <div>预计生成点数：{{ analogScaleCalibrationSummary.generatedPointCount }}</div>
                          </div>
                          <div class="scale-preview">
                            <svg viewBox="0 0 100 100" aria-label="刻度标定点预览">
                              <circle
                                :cx="analogScaleCalibrationPreview.center.x"
                                :cy="analogScaleCalibrationPreview.center.y"
                                :r="analogScaleCalibrationPreview.radius"
                                class="scale-preview__dial"
                              />
                              <line
                                :x1="analogScaleCalibrationPreview.center.x"
                                :y1="analogScaleCalibrationPreview.center.y"
                                :x2="analogScaleCalibrationPreview.points[0]?.x || analogScaleCalibrationPreview.center.x"
                                :y2="analogScaleCalibrationPreview.points[0]?.y || analogScaleCalibrationPreview.center.y"
                                class="scale-preview__needle scale-preview__needle--start"
                              />
                              <line
                                :x1="analogScaleCalibrationPreview.center.x"
                                :y1="analogScaleCalibrationPreview.center.y"
                                :x2="analogScaleCalibrationPreview.points[analogScaleCalibrationPreview.points.length - 1]?.x || analogScaleCalibrationPreview.center.x"
                                :y2="analogScaleCalibrationPreview.points[analogScaleCalibrationPreview.points.length - 1]?.y || analogScaleCalibrationPreview.center.y"
                                class="scale-preview__needle scale-preview__needle--end"
                              />
                              <circle
                                v-for="point in analogScaleCalibrationPreview.points"
                                :key="`${point.angle}-${point.value}`"
                                :cx="point.x"
                                :cy="point.y"
                                :r="point.isMajor ? 2.4 : 1.2"
                                :class="point.isMajor ? 'scale-preview__point scale-preview__point--major' : 'scale-preview__point'"
                              />
                            </svg>
                          </div>
                        </div>
                      </el-form-item>
                      <el-form-item label="刻度操作" class="roi-editor__full">
                        <div class="roi-preset-toolbar">
                          <el-button size="small" type="primary" plain @click="generateAnalogScaleCalibrationPoints">
                            一键生成标定点
                          </el-button>
                          <span class="baseline-actions__hint">
                            适用于线性刻度表，包含圆形压力/真空表和方形电压/电流表。
                          </span>
                        </div>
                      </el-form-item>
                    </template>
                    <el-form-item label="Pointer Backend">
                      <el-select v-model="selectedRoiDraft.pointer_backend">
                        <el-option
                          v-for="option in meterPointerBackendOptions"
                          :key="option.value"
                          :label="option.label"
                          :value="option.value"
                        />
                      </el-select>
                    </el-form-item>
                    <el-form-item label="表型模板">
                      <el-select v-model="selectedMeterPointerArchetype" placeholder="选择表型模板">
                        <el-option
                          v-for="option in meterPointerArchetypeOptions"
                          :key="option.value"
                          :label="option.label"
                          :value="option.value"
                        />
                      </el-select>
                    </el-form-item>
                    <el-form-item label="模板操作">
                      <el-button size="small" type="primary" plain @click="applySelectedMeterPointerArchetype">
                        套用当前表型模板
                      </el-button>
                    </el-form-item>
                    <el-form-item v-if="selectedRoiDraft.pointer_backend === 'panel_pointer'" label="面板表识别轮廓">
                      <el-select v-model="selectedRoiDraft.panel_detection_profile" clearable placeholder="按表型选择">
                        <el-option label="upper_vertical - 方形电压表/竖针高位" value="upper_vertical" />
                        <el-option label="low_horizontal - 方形电流表/水平低位" value="low_horizontal" />
                        <el-option label="generic - 通用兜底" value="generic" />
                      </el-select>
                    </el-form-item>
                    <el-form-item v-if="selectedMeterPointerGuide" label="识别方式指引" class="roi-editor__full">
                      <div class="meter-pointer-guide">
                        <div class="meter-pointer-guide__head">
                          <strong>{{ selectedMeterPointerGuide.title }}</strong>
                          <span>{{ selectedMeterPointerGuide.scene }}</span>
                          <div>现场约束：{{ selectedMeterPointerGuide.constraintHint }}</div>
                        </div>
                        <div class="meter-pointer-guide__grid">
                          <div>推荐 HSV：{{ selectedMeterPointerGuide.recommendedHsvText }}</div>
                          <div>中心点：{{ selectedMeterPointerGuide.centerHint }}</div>
                          <div>角度范围：{{ selectedMeterPointerGuide.angleHint }}</div>
                          <div>预览验证：{{ selectedMeterPointerGuide.testHint }}</div>
                        </div>
                        <div class="meter-pointer-guide__actions">
                          <el-button size="small" @click="applyPointerBackendRecommendation('round_pressure')">
                            套用圆形压力表参数
                          </el-button>
                          <el-button size="small" @click="applyPointerBackendRecommendation('round_vacuum')">
                            套用圆形真空表参数
                          </el-button>
                          <el-button size="small" @click="applyPointerBackendRecommendation('square_panel_voltage')">
                            套用方形电压表参数
                          </el-button>
                          <el-button size="small" @click="applyPointerBackendRecommendation('square_panel_current')">
                            套用方形电流表参数
                          </el-button>
                        </div>
                      </div>
                    </el-form-item>
                    <el-form-item label="指针 HSV 下限" class="roi-editor__full">
                      <div class="hsv-inputs">
                        <el-input-number
                          v-model="selectedRoiDraft.needle_hsv_lower[0]"
                          aria-label="指针 HSV 下限 H"
                          :min="0"
                          :max="179"
                        />
                        <el-input-number
                          v-model="selectedRoiDraft.needle_hsv_lower[1]"
                          aria-label="指针 HSV 下限 S"
                          :min="0"
                          :max="255"
                        />
                        <el-input-number
                          v-model="selectedRoiDraft.needle_hsv_lower[2]"
                          aria-label="指针 HSV 下限 V"
                          :min="0"
                          :max="255"
                        />
                      </div>
                    </el-form-item>
                    <el-form-item label="指针 HSV 上限" class="roi-editor__full">
                      <div class="hsv-inputs">
                        <el-input-number
                          v-model="selectedRoiDraft.needle_hsv_upper[0]"
                          aria-label="指针 HSV 上限 H"
                          :min="0"
                          :max="179"
                        />
                        <el-input-number
                          v-model="selectedRoiDraft.needle_hsv_upper[1]"
                          aria-label="指针 HSV 上限 S"
                          :min="0"
                          :max="255"
                        />
                        <el-input-number
                          v-model="selectedRoiDraft.needle_hsv_upper[2]"
                          aria-label="指针 HSV 上限 V"
                          :min="0"
                          :max="255"
                        />
                      </div>
                    </el-form-item>
                  </template>
                  <template v-else>
                    <el-form-item v-if="selectedRoiDraft.sub_displays?.length || selectedRoiDraft.field_text_only" class="roi-editor__full">
                      <DigitalMeterFields :roi="selectedRoiDraft" @change-fields="selectedRoiDraft.sub_displays = $event" />
                    </el-form-item>
                    <el-form-item label="小数位">
                      <el-input-number v-model="selectedRoiDraft.digital_decimal_places" :min="0" :max="4" />
                    </el-form-item>
                    <el-form-item label="数字倍率">
                      <el-input-number v-model="selectedRoiDraft.digital_scale" :step="0.1" />
                    </el-form-item>
                    <el-form-item label="数字偏移">
                      <el-input-number v-model="selectedRoiDraft.digital_offset" :step="0.1" />
                    </el-form-item>
                    <el-form-item label="极性">
                      <el-select v-model="selectedRoiDraft.digital_polarity">
                        <el-option label="自动" value="auto" />
                        <el-option label="亮字" value="bright" />
                        <el-option label="暗字" value="dark" />
                      </el-select>
                    </el-form-item>
                    <el-form-item label="OCR增强">
                      <el-switch v-model="selectedRoiDraft.ocr_enabled" />
                    </el-form-item>
                    <el-form-item label="数字最少位数">
                      <el-input-number v-model="selectedRoiDraft.digital_min_digits" :min="0" :max="8" />
                    </el-form-item>
                    <el-form-item label="数字最多位数">
                      <el-input-number v-model="selectedRoiDraft.digital_max_digits" :min="0" :max="8" />
                    </el-form-item>
                    <el-form-item label="识别最小值">
                      <el-input-number v-model="selectedRoiDraft.digital_value_min" />
                    </el-form-item>
                    <el-form-item label="识别最大值">
                      <el-input-number v-model="selectedRoiDraft.digital_value_max" />
                    </el-form-item>
                    <el-form-item label="必须有小数点">
                      <el-switch v-model="selectedRoiDraft.digital_require_decimal_point" />
                    </el-form-item>
                    <el-form-item label="禁止小数点">
                      <el-switch v-model="selectedRoiDraft.digital_forbid_decimal_point" />
                    </el-form-item>
                    <el-form-item label="显示窗X">
                      <el-input-number v-model="selectedRoiDraft.digital_display_crop_x" :min="0" :max="1" :step="0.01" :precision="2" />
                    </el-form-item>
                    <el-form-item label="显示窗Y">
                      <el-input-number v-model="selectedRoiDraft.digital_display_crop_y" :min="0" :max="1" :step="0.01" :precision="2" />
                    </el-form-item>
                    <el-form-item label="显示窗宽">
                      <el-input-number v-model="selectedRoiDraft.digital_display_crop_width" :min="0.01" :max="1" :step="0.01" :precision="2" />
                    </el-form-item>
                    <el-form-item label="显示窗高">
                      <el-input-number v-model="selectedRoiDraft.digital_display_crop_height" :min="0.01" :max="1" :step="0.01" :precision="2" />
                    </el-form-item>
                    <el-form-item label="显示窗框选" class="roi-editor__full">
                      <div class="roi-inline-actions">
                        <el-button size="small" type="primary" plain @click="startDigitalDisplayCropDraw">
                          框选显示窗
                        </el-button>
                        <el-button size="small" @click="resetDigitalDisplayCrop">
                          重置整窗
                        </el-button>
                        <span class="roi-inline-hint">在截图上框选数字显示区域，坐标会自动换算为当前 ROI 内相对比例。</span>
                      </div>
                    </el-form-item>
                    <el-form-item label="显示窗微调" class="roi-editor__full">
                      <div class="roi-inline-actions">
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('left', -0.01)">左移</el-button>
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('left', 0.01)">右移</el-button>
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('top', -0.01)">上移</el-button>
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('top', 0.01)">下移</el-button>
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('width', -0.01)">缩窄</el-button>
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('width', 0.01)">加宽</el-button>
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('height', -0.01)">缩短</el-button>
                        <el-button size="small" @click="nudgeDigitalDisplayCrop('height', 0.01)">加高</el-button>
                      </div>
                    </el-form-item>
                    <el-form-item label="最大跳变值">
                      <el-input-number v-model="selectedRoiDraft.meter_max_delta" :min="0" />
                    </el-form-item>
                    <el-form-item label="最大跳变比例">
                      <el-input-number v-model="selectedRoiDraft.meter_max_change_ratio" :min="0" :max="1" :step="0.05" />
                    </el-form-item>
                    <el-form-item label="MAD倍数">
                      <el-input-number v-model="selectedRoiDraft.meter_mad_multiplier" :min="0" :max="20" :step="0.5" />
                    </el-form-item>
                    <el-form-item label="MAD最小差值">
                      <el-input-number v-model="selectedRoiDraft.meter_mad_min_delta" :min="0" :step="0.1" />
                    </el-form-item>
                    <el-form-item label="平滑帧数">
                      <el-input-number v-model="selectedRoiDraft.meter_stability_window" :min="1" :max="15" />
                    </el-form-item>
                    <el-form-item label="历史参考保留帧数">
                      <el-input-number v-model="selectedRoiDraft.meter_hold_last_good_frames" :min="0" :max="30" />
                    </el-form-item>
                    <p class="roi-editor__full roi-inline-hint">失读或突变拒绝时，历史值仅供参考，不作为当前读数；填 0 不保留。超限后清除旧历史，后续新读数重新建立稳定窗口。持续不可读提示需单独配置。</p>
                    <el-form-item label="OCR后端">
                      <el-select v-model="selectedRoiDraft.ocr_backend">
                        <el-option
                          v-for="option in meterDigitalOcrBackendOptions"
                          :key="option.value"
                          :label="option.label"
                          :value="option.value"
                        />
                      </el-select>
                    </el-form-item>
                    <el-form-item label="OCR置信度">
                      <el-input-number v-model="selectedRoiDraft.ocr_min_confidence" :min="0" :max="1" :step="0.05" />
                    </el-form-item>
                    <el-form-item label="仅数字">
                      <el-switch v-model="selectedRoiDraft.ocr_digits_only" />
                    </el-form-item>
                    <el-form-item v-if="selectedMeterDigitalGuide" label="数字表指引" class="roi-editor__full">
                      <div class="meter-pointer-guide">
                        <div class="meter-pointer-guide__head">
                          <strong>{{ selectedMeterDigitalGuide.title }}</strong>
                          <span>{{ selectedMeterDigitalGuide.scene }}</span>
                        </div>
                        <div class="meter-pointer-guide__grid">
                          <div>小数位：{{ selectedMeterDigitalGuide.decimalHint }}</div>
                          <div>识别后端：{{ selectedMeterDigitalGuide.backendHint }}</div>
                          <div>极性设置：{{ selectedMeterDigitalGuide.polarityHint }}</div>
                          <div>预览验证：{{ selectedMeterDigitalGuide.testHint }}</div>
                        </div>
                        <div class="meter-pointer-guide__actions">
                          <el-button size="small" @click="applyDigitalOcrRecommendation('clean_segment')">
                            套用普通数码管
                          </el-button>
                          <el-button size="small" @click="applyDigitalOcrRecommendation('field_ocr')">
                            套用复杂 LCD/LED 增强
                          </el-button>
                        </div>
                      </div>
                    </el-form-item>
                  </template>
                  <el-form-item label="正常下限">
                    <el-input-number v-model="selectedRoiDraft.normal_min" />
                  </el-form-item>
                  <el-form-item label="正常上限">
                    <el-input-number v-model="selectedRoiDraft.normal_max" />
                  </el-form-item>
                  <el-form-item label="预警下限">
                    <el-input-number v-model="selectedRoiDraft.warning_min" />
                  </el-form-item>
                  <el-form-item label="预警上限">
                    <el-input-number v-model="selectedRoiDraft.warning_max" />
                  </el-form-item>
                  <el-form-item label="报警下限">
                    <el-input-number v-model="selectedRoiDraft.threshold_min" />
                  </el-form-item>
                  <el-form-item label="报警上限">
                    <el-input-number v-model="selectedRoiDraft.threshold_max" />
                  </el-form-item>
                  <el-form-item label="显示精度">
                    <el-input-number v-model="selectedRoiDraft.display_precision" :min="0" :max="3" />
                  </el-form-item>
                </template>

                <template v-else-if="selectedRoiKind === 'switch'">
                  <el-form-item label="开关类型">
                    <el-select v-model="selectedRoiDraft.switch_type">
                      <el-option label="旋钮选择" value="selector" />
                      <el-option label="断路器" value="breaker" />
                      <el-option label="拨动开关" value="toggle" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="识别方式">
                    <el-select v-model="selectedRoiDraft.detect_mode">
                      <el-option label="角度" value="angle" />
                      <el-option label="端点" value="endpoint" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="中心 X">
                    <el-input-number v-model="selectedRoiDraft.center_x" :min="0" />
                  </el-form-item>
                  <el-form-item label="中心 Y">
                    <el-input-number v-model="selectedRoiDraft.center_y" :min="0" />
                  </el-form-item>
                  <el-form-item label="角度下限">
                    <el-input-number v-model="selectedRoiDraft.angle_min" />
                  </el-form-item>
                  <el-form-item label="角度上限">
                    <el-input-number v-model="selectedRoiDraft.angle_max" />
                  </el-form-item>
                  <el-form-item label="正常档位">
                    <el-select v-model="selectedRoiDraft.normal_state" clearable placeholder="选择正常档位">
                      <el-option
                        v-for="state in selectedRoiDraft.states"
                        :key="state.code"
                        :label="state.label || state.code"
                        :value="state.code"
                      />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="报警等级">
                    <el-select v-model="selectedRoiDraft.alarm_severity" placeholder="选择等级">
                      <el-option label="提示" value="info" />
                      <el-option label="告警" value="warning" />
                      <el-option label="严重" value="critical" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="最小置信度">
                    <el-input-number
                      v-model="selectedRoiDraft.min_confidence"
                      :min="0"
                      :max="1"
                      :step="0.05"
                      :precision="2"
                      placeholder="不限制"
                    />
                  </el-form-item>
                  <el-form-item label="置信度差值">
                    <el-input-number
                      v-model="selectedRoiDraft.min_confidence_margin"
                      :min="0"
                      :max="1"
                      :step="0.05"
                      :precision="2"
                      placeholder="不限制"
                    />
                  </el-form-item>
                  <el-form-item label="确认窗口帧">
                    <el-input-number v-model="selectedRoiDraft.state_confirmation_window" :min="1" :max="30" />
                  </el-form-item>
                  <el-form-item label="确认所需帧">
                    <el-input-number v-model="selectedRoiDraft.state_confirmation_required" :min="1" :max="30" />
                  </el-form-item>
                  <el-form-item label="最短保持秒">
                    <el-input-number v-model="selectedRoiDraft.state_hold_seconds" :min="0" :max="60" :step="0.5" />
                  </el-form-item>
                  <el-form-item label="辅助触点ID">
                    <el-input v-model="selectedRoiDraft.electrical_sensor_id" placeholder="可选：传感器ID" />
                  </el-form-item>
                  <el-form-item label="现场标签" class="roi-editor__full">
                    <el-input v-model="selectedRoiDraft.label_hint" placeholder="示例：自动 / 手动，开 / 关" />
                  </el-form-item>
                  <el-form-item label="档位预设" class="roi-editor__full">
                    <div class="switch-state-toolbar">
                      <el-button size="small" @click="applySwitchStatePreset('auto_manual_stop')">自动 / 手动 / 停止</el-button>
                      <el-button size="small" @click="applySwitchStatePreset('auto_manual')">自动 / 手动</el-button>
                      <el-button size="small" @click="applySwitchStatePreset('on_off')">开 / 关</el-button>
                    </div>
                  </el-form-item>
                  <el-form-item label="档位列表" class="roi-editor__full">
                    <div class="switch-state-list">
                      <div
                        v-for="(state, index) in selectedRoiDraft.states"
                        :key="`${selectedRoiDraft.id}-state-${index}`"
                        class="switch-state-row"
                      >
                        <el-input v-model="state.code" placeholder="编码" @change="syncSelectedSwitchStatesText" />
                        <el-input v-model="state.label" placeholder="显示名称" @change="syncSelectedSwitchStatesText" />
                        <el-input-number
                          v-model="state.angle"
                          :min="-360"
                          :max="360"
                          placeholder="角度"
                          @change="syncSelectedSwitchStatesText"
                        />
                        <el-button size="small" @click="removeSwitchState(index)">移除</el-button>
                      </div>
                      <el-button size="small" type="primary" plain @click="addSwitchState">新增档位</el-button>
                    </div>
                  </el-form-item>
                </template>

                <template v-else>
                  <el-form-item label="差异阈值">
                    <el-input-number v-model="selectedRoiDraft.diff_threshold" :min="1" :max="255" />
                  </el-form-item>
                  <el-form-item label="变化比例阈值">
                    <el-input-number
                      v-model="selectedRoiDraft.change_ratio_threshold"
                      :min="0.01"
                      :max="1"
                      :step="0.01"
                      :precision="2"
                    />
                  </el-form-item>
                  <el-form-item label="报警等级">
                    <el-select v-model="selectedRoiDraft.alarm_severity" placeholder="选择等级">
                      <el-option label="提示" value="info" />
                      <el-option label="告警" value="warning" />
                      <el-option label="严重" value="critical" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="基线状态">
                    <div class="baseline-status">
                      <el-tag :type="selectedRoiRuntime?.baseline_message ? 'warning' : (selectedRoiDraft.baseline_captured_at ? 'success' : 'info')">
                        {{ getWaterLeakBaselineText(selectedRoiDraft) }}
                      </el-tag>
                      <span v-if="selectedRoiDraft.baseline_captured_at" class="preview-status__meta">
                        {{ formatTime(selectedRoiDraft.baseline_captured_at) }}
                      </span>
                      <span v-if="selectedRoiRuntime?.baseline_message" class="baseline-actions__hint">
                        {{ selectedRoiRuntime.baseline_message }}
                      </span>
                    </div>
                  </el-form-item>
                  <el-form-item label="基线操作" class="roi-editor__full">
                    <div class="baseline-actions">
                      <el-button :disabled="camera.status !== 'analyzing'" @click="captureWaterLeakBaseline">
                        {{ getWaterLeakBaselineActionText(selectedRoiDraft) }}
                      </el-button>
                      <el-button v-if="selectedRoiDraft.baseline_captured_at" @click="clearWaterLeakBaseline">
                        清除基线
                      </el-button>
                      <span class="baseline-actions__hint">
                        请先保存 ROI，再在摄像头分析中采集基线；清除基线会立即生效。
                      </span>
                    </div>
                  </el-form-item>
                </template>
              </div>

              <div v-if="canConfigureAlarmRules" class="alarm-rules">
                <div class="alarm-rules__head">
                  <div class="alarm-rules__title">报警规则</div>
                  <div class="alarm-rules__actions">
                    <el-button size="small" type="primary" plain @click="addRecommendedAlarmRule">推荐规则</el-button>
                    <el-button size="small" plain @click="addUnreadableAlarmRule">不可读规则</el-button>
                    <el-button size="small" @click="addAlarmRule">新增规则</el-button>
                  </div>
                </div>
                <div class="alarm-rule-list">
                  <div
                    v-for="(rule, ruleIndex) in selectedAlarmRules"
                    :key="rule.id || `rule-${ruleIndex}`"
                    class="alarm-rule-row"
                  >
                    <div class="alarm-rule-row__top">
                      <el-switch v-model="rule.enabled" />
                      <el-input v-model="rule.name" placeholder="规则名称" />
                      <el-select
                        v-model="rule.condition"
                        placeholder="条件"
                        @change="normalizeAlarmRuleCondition(rule)"
                      >
                        <el-option
                          v-for="option in getAlarmRuleConditionOptions()"
                          :key="option.value"
                          :label="option.label"
                          :value="option.value"
                        />
                      </el-select>
                      <el-select v-model="rule.severity" placeholder="等级">
                        <el-option label="提示" value="info" />
                        <el-option label="告警" value="warning" />
                        <el-option label="错误" value="error" />
                        <el-option label="严重" value="critical" />
                      </el-select>
                      <el-button text type="danger" @click="removeAlarmRule(ruleIndex)">删除</el-button>
                    </div>
                    <div class="alarm-rule-row__fields">
                      <el-select
                        v-if="isStateAlarmRule(rule)"
                        v-model="rule.state"
                        placeholder="状态"
                      >
                        <el-option
                          v-for="option in getAlarmRuleStateOptions()"
                          :key="option.value"
                          :label="option.label"
                          :value="option.value"
                        />
                      </el-select>
                      <el-input-number
                        v-if="isThresholdAlarmRule(rule)"
                        v-model="rule.threshold"
                        placeholder="阈值"
                      />
                      <el-input-number
                        v-if="isRangeAlarmRule(rule)"
                        v-model="rule.min"
                        placeholder="最小值"
                      />
                      <el-input-number
                        v-if="isRangeAlarmRule(rule)"
                        v-model="rule.max"
                        placeholder="最大值"
                      />
                      <el-input-number
                        v-model="rule.confirmation_frames"
                        :min="1"
                        :max="30"
                        placeholder="确认帧"
                      />
                      <el-input-number
                        v-model="rule.duration_seconds"
                        :min="0"
                        :max="3600"
                        placeholder="持续秒数"
                      />
                      <el-input v-model="rule.message" placeholder="报警说明" />
                    </div>
                  </div>
                </div>
              </div>
            </el-form>
          </div>

          <el-empty v-else description="请选择一个 ROI 后编辑含义与校准参数。" />
          <el-alert
            v-if="copilotImportedDraftIds.length"
            :type="copilotPreviewAdvice.type"
            :closable="false"
            class="copilot-preview-advice"
            :title="copilotPreviewAdvice.title"
            :description="copilotPreviewAdvice.description"
          />
          <el-button type="primary" size="small" :loading="roiSaving" @click="saveRois">保存 ROI</el-button>
        </div>
      </el-col>
    </el-row>

    <el-dialog v-model="copilotDialogVisible" title="AI Copilot ROI 预览" width="760px">
      <div class="copilot-panel">
        <div class="copilot-panel__hint">
          Beta：用自然语言生成 ROI 与报警规则草稿。默认只导入为本页草稿，人工校准后再点击“保存 ROI”。
        </div>
        <div class="copilot-panel__templates">
          <el-tag size="small" type="info">示例模板</el-tag>
          <div class="copilot-panel__template-list">
            <el-button
              v-for="item in copilotTemplateItems"
              :key="item.text"
              size="small"
              plain
              :loading="copilotTemplatesLoading"
              @click="applyCopilotTemplate(item.text)"
            >
              {{ item.text }}
            </el-button>
          </div>
        </div>
        <el-input
          v-model="copilotMessage"
          type="textarea"
          :rows="4"
          maxlength="500"
          show-word-limit
          placeholder="例如：帮我监测配电房温度表，超过 35 度报警"
        />
        <div class="copilot-panel__actions">
          <el-button type="primary" :loading="copilotSubmitting" @click="submitCopilotDryRun">
            生成预览
          </el-button>
          <el-button :loading="copilotWorkflowSubmitting" @click="submitCopilotWorkflow">
            生成工作流
          </el-button>
          <el-button
            v-if="canUseCopilotPersist"
            :disabled="!copilotDryRunResult?.apply_token || copilotSubmitting"
            :loading="copilotPreparedSubmitting"
            @click="submitCopilotPreparedReport"
          >
            生成确认报告
          </el-button>
        </div>
        <div v-if="canUseCopilotPersist" class="copilot-panel__persist">
          <el-switch
            v-model="copilotEnablePersist"
            inline-prompt
            active-text="真实落库"
            inactive-text="仅预览"
          />
          <span>开启后确认报告会直接调用后端受控落库。</span>
        </div>

        <div class="copilot-report copilot-report--history">
          <div class="copilot-report__header">
            <div>
              <div class="copilot-report__title">历史工作流</div>
              <div class="copilot-report__meta">加载当前摄像机最近的 Copilot 工作流</div>
            </div>
            <el-button size="small" :loading="copilotWorkflowHistoryLoading" @click="loadCopilotWorkflowHistory({ force: true })">
              刷新
            </el-button>
          </div>
          <div v-if="copilotWorkflowHistoryItems.length" class="copilot-report__list">
            <div
              v-for="item in copilotWorkflowHistoryItems"
              :key="item.workflow_id"
              class="copilot-report__row"
            >
              <div>
                <strong>{{ item.message || item.workflow_id }}</strong>
                <span>{{ item.algorithm_type || '-' }} / {{ item.last_action_key || 'no_action' }}</span>
              </div>
              <div class="copilot-report__badges">
                <el-tag size="small" :type="getCopilotWorkflowStatusType(item.status)">
                  {{ getCopilotWorkflowStatusText(item.status) }}
                </el-tag>
                <el-button
                  size="small"
                  :loading="isCopilotWorkflowActionSubmitting(item.workflow_id)"
                  @click="loadCopilotWorkflowDetail(item.workflow_id)"
                >
                  继续
                </el-button>
              </div>
            </div>
          </div>
          <el-empty v-else :description="copilotWorkflowHistoryLoading ? '加载中' : '暂无历史工作流'" />
        </div>

        <div v-if="copilotDryRunResult" class="copilot-report">
          <div class="copilot-report__header">
            <div>
              <div class="copilot-report__title">预览结果</div>
              <div class="copilot-report__meta">{{ copilotDryRunResult.plan?.summary || '-' }}</div>
            </div>
            <el-tag :type="getCopilotPlanStatusType(copilotDryRunResult.plan?.status)">
              {{ getCopilotPlanStatusText(copilotDryRunResult.plan?.status) }}
            </el-tag>
          </div>

          <div class="copilot-report__stats">
            <div>
              <span>新增</span>
              <strong>{{ getCopilotDiffCount(copilotDryRunResult, 'append') }}</strong>
            </div>
            <div>
              <span>跳过</span>
              <strong>{{ getCopilotDiffCount(copilotDryRunResult, 'skip') }}</strong>
            </div>
            <div>
              <span>冲突</span>
              <strong>{{ getCopilotDiffCount(copilotDryRunResult, 'conflicts') }}</strong>
            </div>
            <div>
              <span>写入</span>
              <strong>{{ copilotDryRunResult.will_write ? '是' : '否' }}</strong>
            </div>
          </div>

          <div class="copilot-report__section">
            <div class="copilot-report__section-title">影响摘要</div>
            <div class="copilot-report__impact-grid">
              <div
                v-for="item in getCopilotImpactSummaryRows(copilotDryRunResult)"
                :key="item.key"
                class="copilot-report__impact-item"
              >
                <span>{{ item.label }}</span>
                <strong>{{ item.value }}</strong>
              </div>
            </div>
          </div>

          <div class="copilot-report__section">
            <div class="copilot-report__section-title">变更明细</div>
            <div v-if="getCopilotDiffRows(copilotDryRunResult).length" class="copilot-report__list">
              <div
                v-for="row in getCopilotDiffRows(copilotDryRunResult)"
                :key="row.key"
                class="copilot-report__row"
              >
                <div>
                  <strong>{{ row.name }}</strong>
                  <span>{{ row.detail }}</span>
                  <div v-if="row.message" class="copilot-report__row-message">{{ row.message }}</div>
                  <div v-if="row.badges.length" class="copilot-report__badges">
                    <el-tag
                      v-for="badge in row.badges"
                      :key="badge.text"
                      size="small"
                      :type="badge.type"
                      effect="plain"
                    >
                      {{ badge.text }}
                    </el-tag>
                  </div>
                </div>
                <el-tag size="small" :type="row.tagType">{{ row.statusText }}</el-tag>
              </div>
            </div>
            <el-empty v-else description="暂无 ROI 变更" />
          </div>
        </div>

        <div v-if="copilotPreparedResult" class="copilot-report copilot-report--prepared">
          <div class="copilot-report__header">
            <div>
              <div class="copilot-report__title">确认报告</div>
              <div class="copilot-report__meta">
                {{ copilotPreparedResult.persist_enabled ? '已完成受控落库。' : '已通过安全校验，但仍未写入真实 ROI 配置。' }}
              </div>
            </div>
            <el-tag :type="copilotPreparedResult.persist_enabled ? 'success' : 'warning'">
              {{ copilotPreparedResult.persist_enabled ? '已落库' : '未写入' }}
            </el-tag>
          </div>
          <div class="copilot-report__stats">
            <div>
              <span>可应用</span>
              <strong>{{ copilotPreparedResult.prepared_apply?.applied_changes?.length || 0 }}</strong>
            </div>
            <div>
              <span>已跳过</span>
              <strong>{{ copilotPreparedResult.prepared_apply?.skipped_changes?.length || 0 }}</strong>
            </div>
            <div>
              <span>冲突</span>
              <strong>{{ copilotPreparedResult.prepared_apply?.conflicts?.length || 0 }}</strong>
            </div>
            <div>
              <span>持久化</span>
              <strong>{{ copilotPreparedResult.persist_enabled ? '开启' : '关闭' }}</strong>
            </div>
          </div>
        </div>

        <div v-if="copilotWorkflowResult" class="copilot-report copilot-report--workflow">
          <div class="copilot-report__header">
            <div>
              <div class="copilot-report__title">工作流计划</div>
              <div class="copilot-report__meta">
                {{ copilotWorkflowResult.algorithm_plan?.algorithm_label || '-' }}
              </div>
            </div>
            <el-tag :type="getCopilotWorkflowStatusType(copilotWorkflowResult.status)">
              {{ getCopilotWorkflowStatusText(copilotWorkflowResult.status) }}
            </el-tag>
          </div>
          <div class="copilot-report__section">
            <div class="copilot-report__section-title">阶段</div>
            <div class="copilot-report__list">
              <div
                v-for="stage in copilotWorkflowResult.stages || []"
                :key="stage.key"
                class="copilot-report__row"
              >
                <div>
                  <strong>{{ stage.title }}</strong>
                  <span>{{ stage.detail }}</span>
                </div>
                <el-tag size="small" :type="getCopilotWorkflowStageType(stage.status)">
                  {{ getCopilotWorkflowStageText(stage.status) }}
                </el-tag>
              </div>
            </div>
          </div>
          <div class="copilot-workflow-actions">
            <el-button
              type="success"
              size="small"
              :disabled="!hasCopilotWorkflowAction('write_acceptance_report') || isCopilotWorkflowActionDone('write_acceptance_report')"
              :loading="isCopilotWorkflowActionSubmitting('write_acceptance_report')"
              @click="generateCopilotWorkflowAcceptanceReport"
            >
              生成验收报告
            </el-button>
            <el-button
              type="primary"
              size="small"
              :disabled="!canImportCopilotWorkflowDraft || isCopilotWorkflowActionDone('import_roi_draft')"
              :loading="isCopilotWorkflowActionSubmitting('import_roi_draft')"
              @click="importCopilotPreparedDraft"
            >
              导入工作流 ROI 草稿
            </el-button>
            <el-button
              type="warning"
              size="small"
              :disabled="isCopilotWorkflowActionDone('run_roi_preview') || (!copilotImportedDraftIds.length && totalRoiCount <= 0)"
              :loading="isCopilotWorkflowActionSubmitting('run_roi_preview')"
              @click="startCopilotWorkflowPreview"
            >
              启动 ROI 预览
            </el-button>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button
          type="primary"
          :disabled="!canImportCopilotDraft || copilotPreparedResult?.persist_enabled"
          @click="importCopilotPreparedDraft"
        >
          导入为草稿
        </el-button>
        <el-button @click="copilotDialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="captureDialogVisible" title="采集标注样本" width="560px">
      <el-form :model="captureForm" label-width="120px">
        <el-form-item label="项目">
          <div class="capture-project-row">
            <el-select
              v-model="captureForm.projectId"
              class="capture-project-row__select"
              placeholder="选择标注项目"
            >
              <el-option
                v-for="project in annotationProjects"
                :key="project.id"
                :label="project.name"
                :value="project.id"
              >
                <span>{{ project.name }}</span>
                <span class="capture-project-row__labels">{{ formatCaptureProjectLabels(project.labels) }}</span>
              </el-option>
            </el-select>
            <el-button type="primary" plain :loading="captureProjectSubmitting" @click="createCaptureProject">
              新建火灾/烟雾
            </el-button>
          </div>
        </el-form-item>
        <el-form-item label="文件名前缀">
          <el-input v-model="captureForm.filenamePrefix" placeholder="现场样本" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="captureDialogVisible = false">取消</el-button>
        <el-button @click="openAnnotationWorkspace(captureForm.projectId)">标注队列</el-button>
        <el-button type="primary" :loading="captureSubmitting" @click="submitAnnotationSample">
          加入样本队列
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="customCabinetTemplateTransferVisible"
      :title="customCabinetTemplateTransferTitle"
      width="640px"
    >
      <el-input
        v-model="customCabinetTemplateTransferText"
        class="custom-template-transfer__textarea"
        type="textarea"
        :rows="14"
        :readonly="customCabinetTemplateTransferMode === 'export'"
        spellcheck="false"
        placeholder="粘贴自定义 ROI 模板 JSON"
      />
      <template #footer>
        <el-button @click="customCabinetTemplateTransferVisible = false">关闭</el-button>
        <el-button
          v-if="customCabinetTemplateTransferMode === 'import'"
          type="primary"
          @click="submitCustomCabinetTemplateImport"
        >
          导入
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="customCabinetTemplatePreviewVisible"
      title="应用 ROI 模板"
      width="min(720px, calc(100vw - 24px))"
      top="8vh"
    >
      <div v-if="customCabinetTemplatePreview" class="template-apply-preview">
        <div class="template-apply-preview__header">
          <div>
            <div class="template-apply-preview__name">{{ customCabinetTemplatePreview.name }}</div>
            <div class="template-apply-preview__meta">
              {{ formatTemplatePreviewImage(customCabinetTemplatePreview.source_image) }}
              → {{ formatTemplatePreviewImage(customCabinetTemplatePreview.target_image) }}
            </div>
          </div>
          <el-tag :type="getTemplatePreviewStatusType(customCabinetTemplatePreview.status)">
            {{ getTemplatePreviewStatusText(customCabinetTemplatePreview.status) }}
          </el-tag>
        </div>

        <div class="template-apply-preview__stats">
          <div>
            <span>ROI</span>
            <strong>{{ customCabinetTemplatePreview.counts.total }}</strong>
          </div>
          <div>
            <span>指示灯</span>
            <strong>{{ customCabinetTemplatePreview.counts.indicators }}</strong>
          </div>
          <div>
            <span>仪表</span>
            <strong>{{ customCabinetTemplatePreview.counts.meters }}</strong>
          </div>
          <div>
            <span>开关</span>
            <strong>{{ customCabinetTemplatePreview.counts.switches }}</strong>
          </div>
          <div>
            <span>积水</span>
            <strong>{{ customCabinetTemplatePreview.counts.water_leak_rois }}</strong>
          </div>
          <div>
            <span>缩放</span>
            <strong>{{ formatTemplatePreviewScale(customCabinetTemplatePreview.scale) }}</strong>
          </div>
        </div>

        <div v-if="customCabinetTemplatePreview.messages.length" class="template-apply-preview__messages">
          <el-tag
            v-for="message in customCabinetTemplatePreview.messages"
            :key="message.key"
            :type="getTemplatePreviewMessageType(message.type)"
          >
            {{ message.text }}
          </el-tag>
        </div>

        <div class="template-apply-preview__steps">
          <div
            v-for="step in customCabinetTemplatePreview.calibration_steps"
            :key="step.key"
            class="template-apply-preview__step"
            :class="`template-apply-preview__step--${step.status}`"
          >
            <span class="template-apply-preview__dot" />
            <div>
              <div class="template-apply-preview__step-title">{{ step.title }}</div>
              <div class="template-apply-preview__step-detail">{{ step.detail }}</div>
            </div>
          </div>
        </div>

        <div class="template-apply-preview__items">
          <div
            v-for="item in customCabinetTemplatePreview.items"
            :key="`${item.kind}-${item.id}`"
            class="template-apply-preview__item"
          >
            <span>{{ getRoiTypeText(item.kind) }}</span>
            <strong>{{ item.name }}</strong>
            <span>
              x:{{ Math.round(item.box.x) }}
              y:{{ Math.round(item.box.y) }}
              w:{{ Math.round(item.box.width) }}
              h:{{ Math.round(item.box.height) }}
            </span>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="closeCustomCabinetTemplateApplyPreview">取消</el-button>
        <el-button
          type="primary"
          :disabled="customCabinetTemplatePreview?.has_blocking_issues"
          @click="confirmApplyCustomCabinetTemplate"
        >
          应用模板
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="copyDialogVisible" :title="copyDialogTitle" width="680px">
      <el-radio-group v-model="copyMode" class="copy-dialog__mode" @change="clearCopyState">
        <el-radio-button value="alarm_rules">仅报警规则</el-radio-button>
        <el-radio-button value="full_profile">完整 ROI 配置</el-radio-button>
      </el-radio-group>
      <div class="copy-dialog__hint">
        {{ copyDialogHint }}
      </div>
      <div class="copy-dialog__quick-actions">
        <el-button
          size="small"
          :disabled="copyTargetGroups.all.disabled"
          @click="selectCopyTargetGroup('all')"
        >
          {{ copyTargetGroups.all.label }}
        </el-button>
        <el-button
          size="small"
          :disabled="copyTargetGroups.sameRoom.disabled"
          @click="selectCopyTargetGroup('sameRoom')"
        >
          {{ copyTargetGroups.sameRoom.label }}
        </el-button>
        <el-button
          size="small"
          :disabled="copyTargetGroups.sameCabinetType.disabled"
          @click="selectCopyTargetGroup('sameCabinetType')"
        >
          {{ copyTargetGroups.sameCabinetType.label }}
        </el-button>
        <el-button size="small" @click="clearCopyTargets">清空</el-button>
      </div>
      <el-checkbox
        v-if="copyMode === 'alarm_rules'"
        v-model="copyReplaceExisting"
        class="copy-dialog__option"
        @change="clearCopyResult"
      >
        替换目标 ROI 上已有启用报警规则
      </el-checkbox>
      <el-checkbox-group v-model="copyTargetIds" class="copy-dialog__list" @change="clearCopyState">
        <el-checkbox v-for="item in copyCandidates" :key="item.id" :label="item.id">
          {{ item.name }} / {{ item.room || '-' }}
        </el-checkbox>
      </el-checkbox-group>
      <div
        v-if="copyMode === 'alarm_rules' && copyManualMappingRows.length > 0"
        class="copy-dialog__mapping"
      >
        <div class="copy-dialog__mapping-header">
          <strong>人工 ROI 映射</strong>
          <el-tag size="small" type="warning">{{ copyManualMappingRows.length }} ROI</el-tag>
        </div>
        <div class="copy-dialog__mapping-list">
          <div
            v-for="row in copyManualMappingRows"
            :key="row.key"
            class="copy-dialog__mapping-row"
          >
            <div class="copy-dialog__mapping-source">
              <strong>{{ row.camera_name }}</strong>
              <span>{{ getRoiTypeText(row.roi_type) }} / {{ row.source_roi_name }}</span>
            </div>
            <el-select
              v-model="row.target_roi_id"
              clearable
              filterable
              placeholder="目标 ROI"
              class="copy-dialog__mapping-select"
            >
              <el-option
                v-for="option in getCopyMappingOptions(row)"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
          </div>
        </div>
      </div>
      <div v-if="copyResultSummary" class="copy-dialog__result">
        <div class="copy-dialog__result-header">
          <strong>最近复制结果</strong>
          <el-tag size="small" :type="getCopyResultTagType(copyResultSummary.status)">
            {{ getCopyResultStatusText(copyResultSummary.status) }}
          </el-tag>
        </div>
        <div class="copy-dialog__result-message">{{ copyResultSummary.message }}</div>
        <div class="copy-dialog__result-list">
          <div
            v-for="row in copyResultSummary.rows"
            :key="row.camera_id"
            class="copy-dialog__result-row"
          >
            <div>
              <strong>{{ row.camera_name }}</strong>
              <span>{{ row.detail }}</span>
            </div>
            <el-tag size="small" :type="getCopyResultTagType(row.status_text)">
              {{ row.status_text }}
            </el-tag>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="copyDialogVisible = false">取消</el-button>
        <el-button
          v-if="copyMode === 'alarm_rules'"
          :loading="copyPreviewSubmitting"
          :disabled="copyTargetIds.length === 0 || copySubmitting"
          @click="previewCopyImpact"
        >
          预览影响
        </el-button>
        <el-button
          type="primary"
          :loading="copySubmitting"
          :disabled="copyTargetIds.length === 0 || copyPreviewSubmitting"
          @click="submitCopy"
        >
          {{ copySubmitText }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElButton,
  ElCol,
  ElDescriptions,
  ElDescriptionsItem,
  ElEmpty,
  ElCheckbox,
  ElCheckboxGroup,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElRadioButton,
  ElRadioGroup,
  ElRow,
  ElSelect,
  ElSwitch,
  ElTag
} from 'element-plus'
import { cabinetRoiTemplateApi, cameraApi, copilotApi } from '@/api'
import RoiPointVerification from '@/components/RoiPointVerification.vue'
import CabinetVerificationSummary from '@/components/CabinetVerificationSummary.vue'
import DigitalMeterFields from '@/components/DigitalMeterFields.vue'
import { preserveMeterAdvancedConfig } from '@/utils/digitalMeterFields'
import { projectRoiForDisplay, mergeRoiResultReceipt } from '@/utils/roiFreshness'
import { buildCabinetTemplateBinding, filterCabinetTemplates, formatCabinetTemplateLabel, normalizeCabinetIdentity, pruneCabinetTemplateBindings } from '@/utils/cabinetIdentity'
import { useAnnotationStore } from '@/stores/annotation'
import { useOperationsStore } from '@/stores/operations'
import { getRiskProfileLabel, getRoomTypeLabel } from '@/utils/cameraRiskProfiles'
import {
  getDisplayCameraName,
  getDisplayLabel,
  getDisplayLocationName,
  getDisplayRoomName
} from '@/utils/monitorDisplay'
import {
  buildCaptureSamplePayload,
  buildDefaultFireSmokeProjectDraft,
  getVisualLabelText
} from '@/utils/annotationWorkspace'
import {
  applyFieldCalibrationToRoi,
  buildFieldCalibrationChecklist,
  buildFieldCalibrationDraft
} from '@/utils/roiFieldCalibration'
import {
  CABINET_TEMPLATE_CATEGORY_OPTIONS,
  applyCabinetTemplateAlarmRulesToRois,
  buildCabinetAlarmRuleCoverage,
  buildCameraDetailPollingPlan,
  buildCameraDetailRoiList,
  buildCameraDetailRoiPayload,
  buildCabinetRoiTemplateDraft,
  buildRoiAlarmRuleCopyResultSummary,
  buildRoiAlarmRuleCopyTargetGroups,
  buildRoiAlarmRuleCopyManualMappingRows,
  buildRoiAlarmRuleCopyTargetRoiOptions,
  buildCustomCabinetRoiTemplate,
  buildCustomCabinetTemplateApplyPreview,
  buildCustomCabinetRoiTemplateDraft,
  buildDefaultAlarmRule,
  buildAnalogMeterScaleCalibrationPoints,
  buildAnalogMeterScaleCalibrationPreview,
  summarizeAnalogMeterScaleCalibration,
  buildRecommendedCabinetAlarmRule,
  buildRoiCalibrationSummary,
  buildRoiWizardSteps,
  buildSceneConfigPatch,
  buildTemplateCalibrationChecklist,
  buildTemplateCalibrationSaveState,
  buildUnreadableCabinetAlarmRule,
  createSingleFlightRunner,
  findCameraDetailRoiById,
  exportCustomCabinetRoiTemplates,
  exportMeterPointerArchetypeTemplate,
  importCustomCabinetRoiTemplates,
  MONITOR_REALTIME_EVENT,
  formatRoiValue,
  formatThresholdRange,
  getCameraDetailRoiListEmptyText,
  getCameraDetailRoiRuntimeEmptyText,
  getCabinetIndicatorPreset,
  getMeterDigitalOcrBackendGuide,
  getMeterDigitalOcrBackendOptions,
  getMeterPointerArchetypeOptions,
  getMeterPointerBackendGuide,
  getMeterPointerBackendOptions,
  deleteCustomCabinetRoiTemplate,
  loadCustomCabinetRoiTemplates,
  getRoiRuntimeHint,
  getSeverityBorderColor,
  getSeverityFillColor,
  getSwitchStatePreset,
  getWaterLeakBaselineActionText,
  getWaterLeakBaselineText,
  isCameraDetailNotFoundError,
  maskStreamCredential,
  getSeverityTagType,
  getSeverityText,
  normalizeAlarmRules,
  applyCabinetMeterPreset,
  applyMeterDigitalOcrRecommendation,
  applyMeterPointerBackendRecommendation,
  saveCustomCabinetRoiTemplate,
  serializeRoiAlarmRuleCopyMappings,
  shouldFetchCameraRuntime,
  sortRoiResults,
  summarizeRoiSaveResults,
  validateCameraDetailRoiPayloads
} from '@/utils/roiRealtime'
import { getCameraSnapshotEmptyText } from '@/utils/watchboardStatusPoster'
import {
  buildWaterAcceptanceRoomRoute,
  buildWaterAcceptanceRemediationCompletionState,
  buildWaterAcceptanceRemediationQueueState,
  buildWaterAcceptanceRemediationRoute,
  parseWaterAcceptanceRemediationQuery
} from '@/utils/waterAcceptanceRouteQuery'

const route = useRoute()
const router = useRouter()
const annotationStore = useAnnotationStore()
const operationsStore = useOperationsStore()

const camera = ref(null)
const stats = ref(null)
const receivedRoiResults = ref([])
const roiReceivedMonotonic = ref(performance.now())
const roiFreshnessClock = ref(performance.now())
let roiFreshnessTimer = null
const roiResults = computed(() => receivedRoiResults.value.map(item => projectRoiForDisplay(item,
  Math.max(0, (roiFreshnessClock.value - roiReceivedMonotonic.value) / 1000))))
const snapshotSrc = ref('')
const drawMode = ref(false)
const showAllRois = ref(false)
const roiType = ref('indicator')
const currentRect = ref(null)
const sceneForm = ref(buildSceneConfigPatch())
const indicatorRois = ref([])
const meterRois = ref([])
const switchRois = ref([])
const waterLeakRois = ref([])
const customCabinetTemplates = ref(loadCustomCabinetRoiTemplates())
const customCabinetTemplateName = ref('')
const cabinetTemplateBindings = ref([])
const verificationRefreshKey = ref(0)
const roiSaving = ref(false)
const cabinetBindingsChanged = computed(() => JSON.stringify(cabinetTemplateBindings.value) !== JSON.stringify(camera.value?.config?.cabinet_template_bindings || []))
const cabinetTemplateQuery = ref('')
const cabinetIdentity = ref(normalizeCabinetIdentity())
const cabinetIdentityRoomOptions = [
  { value: 'water_pump', label: '水泵房' }, { value: 'power_distribution', label: '配电房' },
  { value: 'fire_pump', label: '消防泵房' }, { value: 'air_conditioning', label: '空调机房' },
  { value: 'elevator', label: '电梯机房' }, { value: 'generator', label: '发电机房' }
]
const filteredCustomCabinetTemplates = computed(() => filterCabinetTemplates(customCabinetTemplates.value, cabinetTemplateQuery.value))
const selectedCustomCabinetTemplateId = ref('')
const selectedMeterPointerArchetype = ref('round_pressure')
const toolbarMeterPointerArchetype = ref('round_pressure')
const selectedRoiFieldCalibrationDraft = ref(buildFieldCalibrationDraft('indicator'))
const customCabinetTemplateTransferVisible = ref(false)
const customCabinetTemplateTransferMode = ref('export')
const customCabinetTemplateTransferText = ref('')
const customCabinetTemplatePreviewVisible = ref(false)
const customCabinetTemplatePreview = ref(null)
const customCabinetTemplatePreviewSource = ref(null)

function getDisplayCameraTitle(cameraItem) {
  if (!cameraItem) {
    return '摄像头详情'
  }
  return getDisplayCameraName(cameraItem)
}
const templateCalibrationSession = ref(null)
const templateCalibrationSaving = ref(false)
const customCabinetSharedLoading = ref(false)
const customCabinetSharedSaving = ref(false)
const customCabinetSharedUpdating = ref(false)
const customCabinetSharedDeleting = ref(false)
const dragStart = ref(null)
const selectedRoiId = ref('')
const imageMetrics = ref({ displayWidth: 0, displayHeight: 0, naturalWidth: 0, naturalHeight: 0 })
const digitalDisplayCropDrawMode = ref(false)
const digitalDisplayCropDrag = ref(null)
const reliabilityConfig = ref(buildDefaultReliabilityConfig())
const fireSmokeProfileText = ref('{}')
const liveAvailability = ref({
  snapshotUnavailable: false,
  statsUnavailable: false
})
const snapshotEmptyText = computed(() => getCameraSnapshotEmptyText({
  status: camera.value?.status,
  snapshotUnavailable: liveAvailability.value.snapshotUnavailable
}))
const previewDuration = ref(90)
const previewState = ref(null)
const copilotDialogVisible = ref(false)
const copilotMessage = ref('')
const copilotSubmitting = ref(false)
const copilotWorkflowSubmitting = ref(false)
const copilotPreparedSubmitting = ref(false)
const copilotDryRunResult = ref(null)
const copilotPreparedResult = ref(null)
const copilotWorkflowResult = ref(null)
const copilotWorkflowActionSubmitting = ref({})
const copilotWorkflowHistoryLoading = ref(false)
const copilotWorkflowHistoryItems = ref([])
const copilotTemplatesLoading = ref(false)
const copilotTemplateItems = ref([])
const copilotEnablePersist = ref(false)
const copilotImportedDraftIds = ref([])
const copilotSettings = ref({
  enabled: true,
  beta: true,
  persist_enabled: false,
  default_mode: 'preview_then_manual_save'
})
const captureDialogVisible = ref(false)
const captureSubmitting = ref(false)
const captureProjectSubmitting = ref(false)
const captureForm = ref({
  projectId: '',
  filenamePrefix: ''
})
const copyDialogVisible = ref(false)
const copyTargetIds = ref([])
const copyCandidates = ref([])
const copyMode = ref('alarm_rules')
const copyReplaceExisting = ref(false)
const copySubmitting = ref(false)
const copyPreviewSubmitting = ref(false)
const copyResultSummary = ref(null)
const copyManualMappingRows = ref([])
const remediationCompletionCheckRequested = ref(false)
const remediationCompletionNotice = ref(null)
const copyTargetGroups = computed(() => buildRoiAlarmRuleCopyTargetGroups({
  currentCamera: camera.value || {},
  candidates: copyCandidates.value
}))
const copyTargetRoiOptions = computed(() => buildRoiAlarmRuleCopyTargetRoiOptions(copyCandidates.value))
const copyDialogTitle = computed(() => (
  copyMode.value === 'alarm_rules' ? '复制报警规则' : '复制 ROI 配置'
))
const copyDialogHint = computed(() => (
  copyMode.value === 'alarm_rules'
    ? '仅把指示灯、仪表、开关的报警规则复制到匹配的目标 ROI，目标位置和校准参数保持不变。'
    : '替换目标机位的 ROI 布局和报警规则。复制使用原始像素坐标，不随分辨率缩放；需重新核对位置、量程、单位与亮灭含义。源机位的现场标定标记、仪表实测映射、积水基线和设备关联会清除；尺寸不同时建议使用柜型模板。'
))
const copySubmitText = computed(() => (
  copyMode.value === 'alarm_rules' ? '复制规则' : '复制配置'
))
const waterAcceptanceRemediation = computed(() => parseWaterAcceptanceRemediationQuery(route.query))
const waterAcceptanceRoomEntry = computed(() => {
  const room = waterAcceptanceRemediation.value.room
  if (!room) {
    return null
  }
  return (operationsStore.overview?.water_acceptance?.rooms || []).find(item => item.room_name === room) || null
})
const waterAcceptanceRemediationQueue = computed(() => buildWaterAcceptanceRemediationQueueState({
  targets: waterAcceptanceRoomEntry.value?.remediation_targets || [],
  currentCameraId: route.params.id,
  currentQuery: waterAcceptanceRemediation.value
}))

let snapshotTimer = null
let runtimeTimer = null

const alarmRuleConditionOptions = {
  indicator: [
    { label: '状态为', value: 'state_is' },
    { label: '状态不是', value: 'state_not' },
    { label: '不可用', value: 'unavailable' }
  ],
  meter: [
    { label: '数值大于', value: 'value_gt' },
    { label: '数值小于', value: 'value_lt' },
    { label: '超出范围', value: 'value_outside_range' },
    { label: '不可用', value: 'unavailable' }
  ],
  switch: [
    { label: '状态为', value: 'state_is' },
    { label: '状态不是', value: 'state_not' },
    { label: '不可用', value: 'unavailable' }
  ]
}

function getAllRoiCollections() {
  return {
    indicators: indicatorRois.value,
    meters: meterRois.value,
    switches: switchRois.value,
    waterLeakRois: waterLeakRois.value
  }
}

const totalRoiCount = computed(() =>
  indicatorRois.value.length + meterRois.value.length + switchRois.value.length + waterLeakRois.value.length
)
const activeRois = computed(() => buildCameraDetailRoiList({
  kind: roiType.value,
  showAll: showAllRois.value,
  ...getAllRoiCollections()
}))
const annotationProjects = computed(() => annotationStore.projects)
const hasRoiResults = computed(() => roiResultSections.value.some(section => section.items.length > 0))
const selectedRoiEntry = computed(() => findCameraDetailRoiById({
  roiId: selectedRoiId.value,
  ...getAllRoiCollections()
}))
const selectedRoiDraft = computed(() => selectedRoiEntry.value?.roi || null)
const selectedRoiKind = computed(() => selectedRoiEntry.value?.roi_type || roiType.value)
const selectedPointHasUnsavedChanges = computed(() => {
  const kind = selectedRoiKind.value
  const current = selectedRoiDraft.value
  const saved = (kind === 'indicator' ? camera.value?.indicators : camera.value?.meters)?.find(item => item.id === current?.id)
  if (!current || !saved) return true
  const hydrated = kind === 'indicator' ? hydrateIndicatorRoi(saved) : hydrateMeterRoi(saved)
  return JSON.stringify(buildCameraDetailRoiPayload([current], kind)) !== JSON.stringify(buildCameraDetailRoiPayload([hydrated], kind))
})
const selectedCustomCabinetTemplate = computed(() => (
  customCabinetTemplates.value.find(item => item.id === selectedCustomCabinetTemplateId.value) || null
))
const cabinetTemplateRoiCount = computed(() => indicatorRois.value.length + meterRois.value.length + switchRois.value.length)
const canSaveSharedCabinetTemplate = computed(() => Boolean(selectedCustomCabinetTemplate.value) || cabinetTemplateRoiCount.value > 0)
const canApplySelectedTemplateRules = computed(() => Boolean(selectedCustomCabinetTemplate.value) && cabinetTemplateRoiCount.value > 0)
const customCabinetTemplateTransferTitle = computed(() => (
  customCabinetTemplateTransferMode.value === 'import'
    ? '导入自定义 ROI 模板'
    : '导出自定义 ROI 模板'
))
const canConfigureAlarmRules = computed(() => ['indicator', 'meter', 'switch'].includes(selectedRoiKind.value))
const selectedAlarmRules = computed(() => (
  canConfigureAlarmRules.value && Array.isArray(selectedRoiDraft.value?.alarm_rules)
    ? selectedRoiDraft.value.alarm_rules
    : []
))
const selectedRoiCalibrationSummary = computed(() => buildRoiCalibrationSummary({
  roi: selectedRoiDraft.value,
  runtime: selectedRoiRuntime.value,
  cameraStatus: camera.value?.status,
  previewActive: Boolean(previewState.value?.preview_active)
}))
const selectedRoiFieldCalibrationChecklist = computed(() => buildFieldCalibrationChecklist(
  selectedRoiKind.value,
  selectedRoiFieldCalibrationDraft.value
))
const selectedRoiFieldCalibrationHint = computed(() => {
  const hintMap = {
    indicator: '先选颜色和亮灭语义，再把结果写回当前指示灯 ROI。',
    meter: '先选模拟/数字表类型，再把量程、OCR 后端和阈值写回当前仪表 ROI。',
    switch: '先选档位预设，再把状态列表和正常档位写回当前开关 ROI。',
    water_leak: '先选阈值，再把变化比例和报警等级写回当前积水 ROI。'
  }
  return hintMap[selectedRoiKind.value] || '请选择一个 ROI 类型。'
})
const selectedRoiValidationIssues = computed(() => {
  const roi = selectedRoiDraft.value
  if (!roi) {
    return []
  }
  const validation = validateCameraDetailRoiPayloads(buildRoiPayloadDraft())
  return validation.issues.filter(issue => (
    issue.roi_id === roi.id || issue.roi_name === roi.name
  ))
})
const allRoiValidationIssues = computed(() => validateCameraDetailRoiPayloads(buildRoiPayloadDraft()).issues || [])
const cabinetAlarmRuleCoverage = computed(() => buildCabinetAlarmRuleCoverage({
  indicators: indicatorRois.value,
  meters: meterRois.value,
  switches: switchRois.value,
  validationIssues: allRoiValidationIssues.value
}))
const selectedRoiWizardSteps = computed(() => buildRoiWizardSteps({
  roi: selectedRoiDraft.value,
  roiKind: selectedRoiKind.value,
  runtime: selectedRoiRuntime.value,
  validationIssues: selectedRoiValidationIssues.value,
  previewActive: Boolean(previewState.value?.preview_active)
}))
const canUseCopilotPersist = computed(() => Boolean(copilotSettings.value?.persist_enabled))
const copilotImportedDraftHasRuntimeResult = computed(() => {
  const importedIds = new Set(copilotImportedDraftIds.value.map(id => String(id || '').trim()).filter(Boolean))
  if (!importedIds.size) {
    return false
  }
  return roiResults.value.some(item => importedIds.has(String(item?.roi_id || '').trim()))
})
const copilotPreviewAdvice = computed(() => {
  if (copilotImportedDraftHasRuntimeResult.value) {
    return {
      type: 'success',
      title: 'Copilot 草稿已有 ROI 预览结果',
      description: '请复核画面位置、识别值和报警规则，确认无误后再保存 ROI。'
    }
  }
  return {
    type: 'warning',
    title: 'Copilot 草稿需要先跑 ROI 预览',
    description: '请点击本页“开始预览”，确认导入的 ROI 能产生运行时识别结果后再保存。'
  }
})
const canImportCopilotDraft = computed(() => {
  if (copilotPreparedResult.value?.persist_enabled) {
    return false
  }
  const preparedChanges = copilotPreparedResult.value?.prepared_apply?.applied_changes || []
  const previewChanges = copilotDryRunResult.value?.diff_preview?.append || []
  const workflowChanges = copilotWorkflowResult.value?.diff_preview?.append || []
  return preparedChanges.length > 0 || previewChanges.length > 0 || workflowChanges.length > 0
})
const canImportCopilotWorkflowDraft = computed(() => (
  Array.isArray(copilotWorkflowResult.value?.diff_preview?.append)
  && copilotWorkflowResult.value.diff_preview.append.length > 0
))
const isRoiEditingActive = computed(() => Boolean(selectedRoiDraft.value))
const roiListEmptyText = computed(() => getCameraDetailRoiListEmptyText({
  kind: roiType.value,
  showAll: showAllRois.value,
  totalCount: totalRoiCount.value,
  scopedCount: activeRois.value.length
}))
const roiRuntimeEmptyText = computed(() => getCameraDetailRoiRuntimeEmptyText({
  status: camera.value?.status,
  roiCount: totalRoiCount.value
}))

const roiResultsById = computed(() => {
  const index = {}
  for (const item of roiResults.value) {
    if (item?.roi_id) {
      index[item.roi_id] = item
    }
  }
  return index
})
const selectedRoiRuntime = computed(() => roiResultsById.value[selectedRoiId.value] || null)
const meterPointerBackendOptions = getMeterPointerBackendOptions()
const meterPointerArchetypeOptions = getMeterPointerArchetypeOptions()
const meterDigitalOcrBackendOptions = getMeterDigitalOcrBackendOptions()
const selectedMeterPointerGuide = computed(() => {
  if (!selectedRoiDraft.value || selectedRoiKind.value !== 'meter' || selectedRoiDraft.value.meter_type === 'digital') {
    return null
  }
  return getMeterPointerBackendGuide(selectedRoiDraft.value.pointer_backend)
})
const selectedMeterDigitalGuide = computed(() => {
  if (!selectedRoiDraft.value || selectedRoiKind.value !== 'meter' || selectedRoiDraft.value.meter_type !== 'digital') {
    return null
  }
  return getMeterDigitalOcrBackendGuide(selectedRoiDraft.value.ocr_backend)
})
const analogScaleCalibrationSummary = computed(() => {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type === 'digital' || !roi.scale_calibration_enabled) {
    return {
      totalMinorDivisions: 0,
      generatedPointCount: 0,
      predictedScaleMax: roi?.scale_max ?? 0
    }
  }
  return summarizeAnalogMeterScaleCalibration(roi)
})
const analogScaleCalibrationPreview = computed(() => {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type === 'digital' || !roi.scale_calibration_enabled) {
    return { center: { x: 50, y: 50 }, radius: 42, points: [] }
  }
  return buildAnalogMeterScaleCalibrationPreview(roi)
})
const digitalDisplayCropOverlay = computed(() => {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type !== 'digital') {
    return null
  }
  const x = Number(roi.x ?? 0)
  const y = Number(roi.y ?? 0)
  const width = Number(roi.width ?? 0)
  const height = Number(roi.height ?? 0)
  if (width <= 0 || height <= 0) {
    return null
  }
  return {
    x: x + width * Number(roi.digital_display_crop_x ?? 0),
    y: y + height * Number(roi.digital_display_crop_y ?? 0),
    width: width * Number(roi.digital_display_crop_width ?? 1),
    height: height * Number(roi.digital_display_crop_height ?? 1)
  }
})
const digitalDisplayCropHandles = computed(() => (
  digitalDisplayCropOverlay.value
    ? [
        { key: 'nw', style: { left: '-6px', top: '-6px' } },
        { key: 'ne', style: { right: '-6px', top: '-6px' } },
        { key: 'n', style: { left: 'calc(50% - 6px)', top: '-6px' } },
        { key: 'w', style: { left: '-6px', top: 'calc(50% - 6px)' } },
        { key: 'e', style: { right: '-6px', top: 'calc(50% - 6px)' } },
        { key: 's', style: { left: 'calc(50% - 6px)', bottom: '-6px' } },
        { key: 'sw', style: { left: '-6px', bottom: '-6px' } },
        { key: 'se', style: { right: '-6px', bottom: '-6px' } }
      ]
    : []
))
const templateCalibrationRois = computed(() => {
  const sessionRois = templateCalibrationSession.value?.rois || []
  if (!sessionRois.length) {
    return []
  }
  const collections = {
    indicator: indicatorRois.value,
    meter: meterRois.value,
    switch: switchRois.value,
    water_leak: waterLeakRois.value
  }
  return sessionRois.map(item => {
    const kind = item.roi_type || item.type || 'indicator'
    const current = (collections[kind] || []).find(roi => roi.id === item.id)
    return {
      ...item,
      ...(current || {}),
      roi_type: kind
    }
  })
})
const templateCalibrationChecklist = computed(() => {
  if (!templateCalibrationSession.value) {
    return null
  }
  return buildTemplateCalibrationChecklist({
    templateName: templateCalibrationSession.value.templateName,
    rois: templateCalibrationRois.value,
    runtimeById: roiResultsById.value,
    validationIssues: allRoiValidationIssues.value,
    previewActive: Boolean(previewState.value?.preview_active)
  })
})
const templateCalibrationSaveState = computed(() => buildTemplateCalibrationSaveState(templateCalibrationChecklist.value))

const overlayRois = computed(() => {
  const decorate = (items, type) => items.map((roi, index) => {
    const fallbackId = roi.id || `${type}-${index + 1}`
    const runtime = roiResultsById.value[fallbackId]
    return {
      ...roi,
      roi_id: fallbackId,
      roi_type: type,
      overlayKey: `${type}-${fallbackId}`,
      displayName: roi.name || `ROI ${index + 1}`,
      severity: runtime?.severity || 'normal',
      is_abnormal: Boolean(runtime?.is_abnormal),
      runtime
    }
  })

  return [
    ...decorate(indicatorRois.value, 'indicator'),
    ...decorate(meterRois.value, 'meter'),
    ...decorate(switchRois.value, 'switch'),
    ...decorate(waterLeakRois.value, 'water_leak')
  ]
})

const roiResultSections = computed(() => {
  const groups = [
    {
      key: 'indicator',
      label: '指示灯',
      items: roiResults.value.filter(item => item.roi_type === 'indicator')
    },
    {
      key: 'meter',
      label: '仪表',
      items: roiResults.value.filter(item => item.roi_type === 'meter')
    },
    {
      key: 'switch',
      label: '开关',
      items: roiResults.value.filter(item => item.roi_type === 'switch')
    },
    {
      key: 'water_leak',
      label: '积水',
      items: roiResults.value.filter(item => item.roi_type === 'water_leak')
    }
  ]

  return groups.map(section => ({
    ...section,
    items: sortRoiResults(section.items)
  }))
})

const roiDebugSummary = computed(() => {
  const items = roiResults.value || []
  return {
    abnormalCount: items.filter(item => item.is_abnormal).length,
    ruleHitCount: items.filter(item => item.rule_id || item.rule_name || item.rule_message).length,
    warningCount: items.filter(item => item.severity === 'warning').length,
    criticalCount: items.filter(item => ['error', 'critical'].includes(item.severity)).length,
    qualityIssueCount: items.filter(item => item.quality_ok === false).length
  }
})

function buildDefaultReliabilityConfig() {
  return {
    critical_mode: false,
    target_alarm_latency_seconds: 3.0,
    fire_confirmation_frames: 3,
    smoke_confirmation_frames: 3,
    water_confirmation_frames: 2,
    intrusion_confirmation_frames: 2,
    indicator_confirmation_frames: 3,
    meter_confirmation_frames: 3,
    recovery_confirmation_frames: 3,
    fire_confirmation_window: 5,
    smoke_confirmation_window: 5,
    intrusion_confirmation_window: 5,
    indicator_confirmation_window: 5,
    meter_confirmation_window: 5,
    fire_recovery_frames: 3,
    smoke_recovery_frames: 5,
    water_recovery_frames: 5,
    intrusion_recovery_frames: 3,
    indicator_recovery_frames: 3,
    meter_recovery_frames: 3,
    water_required_duration_seconds: 5,
    fire_expansion_ratio: 0.1,
    smoke_temporal_change_ratio: 0.05,
    enable_roi_diagnostics: false,
    fire_min_area_ratio: 0,
    smoke_min_area_ratio: 0,
    fire_smoke_day_night_profiles: {},
    roi_dark_threshold: 10,
    roi_bright_threshold: 245,
    roi_blur_threshold: 0,
    roi_quality_failure_frames: 3
  }
}

function syncReliabilityConfig(config) {
  reliabilityConfig.value = {
    ...buildDefaultReliabilityConfig(),
    ...(config || {})
  }
  fireSmokeProfileText.value = JSON.stringify(reliabilityConfig.value.fire_smoke_day_night_profiles || {}, null, 2)
}

function syncSceneForm(config) {
  sceneForm.value = buildSceneConfigPatch(config)
}

function getRoiCollection(kind = roiType.value) {
  if (kind === 'meter') {
    return meterRois.value
  }
  if (kind === 'switch') {
    return switchRois.value
  }
  if (kind === 'water_leak') {
    return waterLeakRois.value
  }
  return indicatorRois.value
}

function getDefaultRoiName(kind, index) {
  const labelMap = {
    indicator: '指示灯',
    meter: '仪表',
    switch: '开关',
    water_leak: '积水'
  }
  return `${labelMap[kind] || 'ROI'} ${index + 1}`
}

function buildRoiId(kind) {
  const items = getRoiCollection(kind)
  let seed = items.length + 1
  let candidate = `${kind}-${seed}`
  while (items.some(item => item.id === candidate)) {
    seed += 1
    candidate = `${kind}-${seed}`
  }
  return candidate
}

function hydrateIndicatorRoi(roi = {}, index = 0) {
  return {
    id: roi.id || `indicator-${index + 1}`,
    name: roi.name || getDefaultRoiName('indicator', index),
    x: Number(roi.x ?? 0),
    y: Number(roi.y ?? 0),
    width: Number(roi.width ?? 0),
    height: Number(roi.height ?? 0),
    enabled: roi.enabled !== false,
    hsv_lower: Array.isArray(roi.hsv_lower) ? [...roi.hsv_lower] : [0, 0, 0],
    hsv_upper: Array.isArray(roi.hsv_upper) ? [...roi.hsv_upper] : [179, 255, 255],
    brightness_min: Number(roi.brightness_min ?? 0),
    brightness_on_threshold: roi.brightness_on_threshold ?? null,
    brightness_off_threshold: roi.brightness_off_threshold ?? null,
    hsv_calibrated: Boolean(roi.hsv_calibrated),
    calibration_version: roi.calibration_version || '',
    calibrated_at: roi.calibrated_at || '',
    calibrated_by: roi.calibrated_by || '',
    calibration_proposal_id: roi.calibration_proposal_id || '',
    calibration_replay_report_path: roi.calibration_replay_report_path || '',
    active_region_shape: roi.active_region_shape || 'ellipse',
    active_region_ratio: Number(roi.active_region_ratio ?? 0.8),
    blink_window_frames: Number(roi.blink_window_frames ?? 15),
    abnormal_confirmation_frames: Number(roi.abnormal_confirmation_frames ?? 3),
    quality_min_brightness: Number(roi.quality_min_brightness ?? 10),
    quality_max_bright_ratio: Number(roi.quality_max_bright_ratio ?? 0.6),
    quality_blur_threshold: Number(roi.quality_blur_threshold ?? 20),
    motion_suppression_threshold: roi.motion_suppression_threshold ?? null,
    occlusion_edge_density_threshold: roi.occlusion_edge_density_threshold ?? null,
    blink_enabled: Boolean(roi.blink_enabled),
    blink_min_hz: Number(roi.blink_min_hz ?? 0),
    blink_max_hz: Number(roi.blink_max_hz ?? 0),
    threshold_min: roi.threshold_min ?? null,
    threshold_max: roi.threshold_max ?? null,
    on_meaning: roi.on_meaning || '',
    off_meaning: roi.off_meaning || '',
    blink_meaning: roi.blink_meaning || '',
    normal_state: roi.normal_state || '',
    alarm_severity: roi.alarm_severity || 'warning',
    min_roi_width_px: Number(roi.min_roi_width_px ?? 0),
    min_roi_height_px: Number(roi.min_roi_height_px ?? 0),
    closeup_required: Boolean(roi.closeup_required),
    dedicated_closeup_camera_id: roi.dedicated_closeup_camera_id || '',
    alarm_rules: normalizeAlarmRules(roi.alarm_rules, 'indicator')
  }
}

function hydrateMeterRoi(roi = {}, index = 0) {
  const centerX = roi.center_x ?? (Number(roi.x ?? 0) + Number(roi.width ?? 0) / 2)
  const centerY = roi.center_y ?? (Number(roi.y ?? 0) + Number(roi.height ?? 0) / 2)
  return {
    id: roi.id || `meter-${index + 1}`,
    name: roi.name || getDefaultRoiName('meter', index),
    x: Number(roi.x ?? 0),
    y: Number(roi.y ?? 0),
    width: Number(roi.width ?? 0),
    height: Number(roi.height ?? 0),
    enabled: roi.enabled !== false,
    meter_type: roi.meter_type || 'analog',
    ...preserveMeterAdvancedConfig(roi),
    scale_min: Number(roi.scale_min ?? 0),
    scale_max: Number(roi.scale_max ?? 100),
    threshold_min: roi.threshold_min ?? null,
    threshold_max: roi.threshold_max ?? null,
    unit: roi.unit || '',
    center_x: Number(centerX ?? 0),
    center_y: Number(centerY ?? 0),
    dial_radius: roi.dial_radius ?? null,
    angle_min: roi.angle_min ?? null,
    angle_max: roi.angle_max ?? null,
    normal_min: roi.normal_min ?? null,
    normal_max: roi.normal_max ?? null,
    warning_min: roi.warning_min ?? null,
    warning_max: roi.warning_max ?? null,
    needle_hsv_lower: Array.isArray(roi.needle_hsv_lower) ? [...roi.needle_hsv_lower] : [],
    needle_hsv_upper: Array.isArray(roi.needle_hsv_upper) ? [...roi.needle_hsv_upper] : [],
    pointer_backend: roi.pointer_backend || 'legacy_farthest_point',
    pointer_min_confidence: roi.pointer_min_confidence ?? null,
    panel_detection_profile: roi.panel_detection_profile || '',
    scale_calibration_enabled: Boolean(roi.scale_calibration_enabled),
    scale_calibration_mode: roi.scale_calibration_mode || 'major',
    scale_major_divisions: Number(roi.scale_major_divisions ?? 0),
    scale_minor_per_major: Number(roi.scale_minor_per_major ?? 0),
    scale_value_per_major: Number(roi.scale_value_per_major ?? 0),
    angle_calibration_points: Array.isArray(roi.angle_calibration_points)
      ? roi.angle_calibration_points.map(point => ({ ...point }))
      : [],
    angle_calibration_origin: roi.angle_calibration_origin ?? null,
    angle_calibration_outside_policy: roi.angle_calibration_outside_policy || 'clamp',
    display_precision: Number(roi.display_precision ?? 0),
    digital_decimal_places: Number(roi.digital_decimal_places ?? 0),
    digital_scale: Number(roi.digital_scale ?? 1),
    digital_offset: Number(roi.digital_offset ?? 0),
    digital_polarity: roi.digital_polarity || 'auto',
    digital_min_digits: Number(roi.digital_min_digits ?? 0),
    digital_max_digits: Number(roi.digital_max_digits ?? 0),
    digital_value_min: roi.digital_value_min ?? null,
    digital_value_max: roi.digital_value_max ?? null,
    digital_require_decimal_point: Boolean(roi.digital_require_decimal_point),
    digital_forbid_decimal_point: Boolean(roi.digital_forbid_decimal_point),
    digital_forbidden_patterns: Array.isArray(roi.digital_forbidden_patterns)
      ? [...roi.digital_forbidden_patterns]
      : [],
    digital_display_crop_required: roi.digital_display_crop_required !== false,
    digital_display_crop_x: Number(roi.digital_display_crop_x ?? 0),
    digital_display_crop_y: Number(roi.digital_display_crop_y ?? 0),
    digital_display_crop_width: Number(roi.digital_display_crop_width ?? 1),
    digital_display_crop_height: Number(roi.digital_display_crop_height ?? 1),
    meter_max_delta: roi.meter_max_delta ?? null,
    meter_max_change_ratio: roi.meter_max_change_ratio ?? null,
    meter_mad_multiplier: roi.meter_mad_multiplier ?? null,
    meter_mad_min_delta: roi.meter_mad_min_delta ?? null,
    meter_stability_window: Number(roi.meter_stability_window ?? 5),
    meter_hold_last_good_frames: Number(roi.meter_hold_last_good_frames ?? 3),
    perspective_points: Array.isArray(roi.perspective_points)
      ? roi.perspective_points.map(point => ({ ...point }))
      : [],
    min_roi_width_px: Number(roi.min_roi_width_px ?? 0),
    min_roi_height_px: Number(roi.min_roi_height_px ?? 0),
    closeup_required: Boolean(roi.closeup_required),
    dedicated_closeup_camera_id: roi.dedicated_closeup_camera_id || '',
    ocr_enabled: Boolean(roi.ocr_enabled),
    ocr_backend: roi.ocr_backend || 'opencv_digit',
    ocr_min_confidence: Number(roi.ocr_min_confidence ?? 0.75),
    ocr_digits_only: roi.ocr_digits_only !== false,
    alarm_rules: normalizeAlarmRules(roi.alarm_rules, 'meter')
  }
}

function hydrateSwitchRoi(roi = {}, index = 0) {
  const states = Array.isArray(roi.states) ? roi.states.map(item => ({ ...item })) : []
  const centerX = roi.center_x ?? (Number(roi.x ?? 0) + Number(roi.width ?? 0) / 2)
  const centerY = roi.center_y ?? (Number(roi.y ?? 0) + Number(roi.height ?? 0) / 2)
  return {
    id: roi.id || `switch-${index + 1}`,
    name: roi.name || getDefaultRoiName('switch', index),
    x: Number(roi.x ?? 0),
    y: Number(roi.y ?? 0),
    width: Number(roi.width ?? 0),
    height: Number(roi.height ?? 0),
    enabled: roi.enabled !== false,
    switch_type: roi.switch_type || 'selector',
    detect_mode: roi.detect_mode || 'angle',
    center_x: Number(centerX ?? 0),
    center_y: Number(centerY ?? 0),
    angle_min: roi.angle_min ?? null,
    angle_max: roi.angle_max ?? null,
    states,
    states_text: JSON.stringify(states, null, 2),
    normal_state: roi.normal_state || '',
    min_confidence: roi.min_confidence ?? null,
    min_confidence_margin: roi.min_confidence_margin ?? null,
    state_hold_seconds: Number(roi.state_hold_seconds ?? 0),
    state_confirmation_window: Number(roi.state_confirmation_window ?? 5),
    state_confirmation_required: Number(roi.state_confirmation_required ?? 3),
    electrical_sensor_id: roi.electrical_sensor_id || '',
    electrical_state_map: { ...(roi.electrical_state_map || {}) },
    electrical_preferred: roi.electrical_preferred !== false,
    motion_suppression_threshold: roi.motion_suppression_threshold ?? null,
    occlusion_edge_density_threshold: roi.occlusion_edge_density_threshold ?? null,
    alarm_severity: roi.alarm_severity || 'warning',
    label_hint: roi.label_hint || '',
    alarm_rules: normalizeAlarmRules(roi.alarm_rules, 'switch')
  }
}

function hydrateWaterLeakRoi(roi = {}, index = 0) {
  const config = roi.config || {}
  return {
    id: roi.id || `water_leak-${index + 1}`,
    name: roi.name || getDefaultRoiName('water_leak', index),
    x: Number(roi.x ?? 0),
    y: Number(roi.y ?? 0),
    width: Number(roi.width ?? 0),
    height: Number(roi.height ?? 0),
    enabled: roi.enabled !== false,
    diff_threshold: Number(roi.diff_threshold ?? config.diff_threshold ?? 20),
    change_ratio_threshold: Number(roi.change_ratio_threshold ?? config.change_ratio_threshold ?? 0.12),
    alarm_severity: roi.alarm_severity || config.alarm_severity || 'warning',
    baseline_image_path: roi.baseline_image_path || config.baseline_image_path || '',
    baseline_captured_at: roi.baseline_captured_at || config.baseline_captured_at || ''
  }
}

function createRoiDraft(kind, rect, index = 0) {
  const normalizedRect = {
    x: Math.round(Number(rect.x ?? 0)),
    y: Math.round(Number(rect.y ?? 0)),
    width: Math.round(Number(rect.width ?? 0)),
    height: Math.round(Number(rect.height ?? 0))
  }
  const roiBase = {
    ...normalizedRect,
    id: buildRoiId(kind),
    name: getDefaultRoiName(kind, index),
    enabled: true
  }

  if (kind === 'meter') {
    return hydrateMeterRoi({
      ...roiBase,
      center_x: roiBase.x + roiBase.width / 2,
      center_y: roiBase.y + roiBase.height / 2
    }, index)
  }

  if (kind === 'switch') {
    return hydrateSwitchRoi({
      ...roiBase,
      center_x: roiBase.x + roiBase.width / 2,
      center_y: roiBase.y + roiBase.height / 2,
      states: getSwitchStatePreset('auto_manual_stop'),
      normal_state: 'auto'
    }, index)
  }

  if (kind === 'water_leak') {
    return hydrateWaterLeakRoi(roiBase, index)
  }

  return hydrateIndicatorRoi(roiBase, index)
}

function getTemplateImageMetrics() {
  return {
    imageWidth: imageMetrics.value.naturalWidth || 1280,
    imageHeight: imageMetrics.value.naturalHeight || 720
  }
}

function getCabinetTemplateStartIndex() {
  return Math.max(
    indicatorRois.value.length,
    meterRois.value.length,
    switchRois.value.length
  ) + 1
}

function ensureUniqueTemplateRoi(kind, roi) {
  const collection = getRoiCollection(kind)
  if (roi?.id && !collection.some(item => item.id === roi.id)) {
    return roi
  }
  return {
    ...roi,
    id: buildRoiId(kind)
  }
}

function appendCabinetTemplateDraft(template) {
  const addedIds = []
  const addedRois = []

  ;(template.indicators || []).forEach(item => {
    const draft = hydrateIndicatorRoi(
      ensureUniqueTemplateRoi('indicator', item),
      indicatorRois.value.length
    )
    indicatorRois.value.push(draft)
    addedIds.push(draft.id)
    addedRois.push({ id: draft.id, name: draft.name, roi_type: 'indicator' })
  })

  ;(template.meters || []).forEach(item => {
    const draft = hydrateMeterRoi(
      ensureUniqueTemplateRoi('meter', item),
      meterRois.value.length
    )
    meterRois.value.push(draft)
    addedIds.push(draft.id)
    addedRois.push({ id: draft.id, name: draft.name, roi_type: 'meter' })
  })

  ;(template.switches || []).forEach(item => {
    const draft = hydrateSwitchRoi(
      ensureUniqueTemplateRoi('switch', item),
      switchRois.value.length
    )
    switchRois.value.push(draft)
    addedIds.push(draft.id)
    addedRois.push({ id: draft.id, name: draft.name, roi_type: 'switch' })
  })

  ;(template.water_leak_rois || []).forEach(item => {
    const draft = hydrateWaterLeakRoi(
      ensureUniqueTemplateRoi('water_leak', item),
      waterLeakRois.value.length
    )
    waterLeakRois.value.push(draft)
    addedIds.push(draft.id)
    addedRois.push({ id: draft.id, name: draft.name, roi_type: 'water_leak' })
  })

  if (addedIds.length > 0) {
    roiType.value = 'indicator'
    showAllRois.value = true
    selectedRoiId.value = addedIds[0]
    ElMessage.success(`${template.name}模板已添加。`)
    scrollToSelectedRoi()
  }

  return addedRois
}

function findCopilotAfterItem(collection, change) {
  const preparedItems = copilotPreparedResult.value?.prepared_apply?.after?.[collection] || []
  const previewItems = copilotDryRunResult.value?.plan?.payload?.[collection] || []
  const workflowItems = copilotWorkflowResult.value?.copilot_plan?.payload?.[collection] || []
  const items = preparedItems.length ? preparedItems : (previewItems.length ? previewItems : workflowItems)
  return items.find(item => item?.id === change?.id) || null
}

function appendCopilotDraftItem(collection, change) {
  const item = findCopilotAfterItem(collection, change)
  if (!item) {
    return null
  }

  if (collection === 'indicators') {
    const draft = hydrateIndicatorRoi(
      ensureUniqueTemplateRoi('indicator', item),
      indicatorRois.value.length
    )
    indicatorRois.value.push(draft)
    return { id: draft.id, name: draft.name, roi_type: 'indicator' }
  }

  if (collection === 'meters') {
    const draft = hydrateMeterRoi(
      ensureUniqueTemplateRoi('meter', item),
      meterRois.value.length
    )
    meterRois.value.push(draft)
    return { id: draft.id, name: draft.name, roi_type: 'meter' }
  }

  if (collection === 'switches') {
    const draft = hydrateSwitchRoi(
      ensureUniqueTemplateRoi('switch', item),
      switchRois.value.length
    )
    switchRois.value.push(draft)
    return { id: draft.id, name: draft.name, roi_type: 'switch' }
  }

  if (collection === 'water_leak_rois') {
    const draft = hydrateWaterLeakRoi(
      ensureUniqueTemplateRoi('water_leak', item),
      waterLeakRois.value.length
    )
    waterLeakRois.value.push(draft)
    return { id: draft.id, name: draft.name, roi_type: 'water_leak' }
  }

  return null
}

async function importCopilotPreparedDraft() {
  const changes = (
    copilotPreparedResult.value?.prepared_apply?.applied_changes?.length
      ? copilotPreparedResult.value.prepared_apply.applied_changes
      : (
          copilotDryRunResult.value?.diff_preview?.append?.length
            ? copilotDryRunResult.value.diff_preview.append
            : copilotWorkflowResult.value?.diff_preview?.append
        )
  ) || []
  if (!changes.length) {
    ElMessage.warning('没有可导入的 Copilot 草稿。')
    return
  }

  const addedRois = changes
    .map(change => appendCopilotDraftItem(change.collection, change))
    .filter(Boolean)

  if (!addedRois.length) {
    ElMessage.warning('Copilot 确认报告中没有找到可导入的 ROI。')
    return
  }

  showAllRois.value = true
  roiType.value = addedRois[0].roi_type || 'indicator'
  selectedRoiId.value = addedRois[0].id
  copilotImportedDraftIds.value = addedRois.map(item => item.id).filter(Boolean)
  await recordCopilotWorkflowAction('import_roi_draft', {
    result: {
      draft_count: addedRois.length,
      draft_ids: copilotImportedDraftIds.value
    }
  })
  copilotDialogVisible.value = false
  ElMessage.success(`已导入 ${addedRois.length} 个 Copilot ROI 草稿，请先启动 ROI 预览并复核结果。`)
  scrollToSelectedRoi()
}

function applyCabinetTemplate(templateKey) {
  const template = buildCabinetRoiTemplateDraft(templateKey, {
    ...getTemplateImageMetrics(),
    idPrefix: templateKey,
    startIndex: getCabinetTemplateStartIndex()
  })
  sceneForm.value = {
    ...sceneForm.value,
    ...template.scene_config,
    cabinet_template_category: templateKey
  }
  const added = appendCabinetTemplateDraft(template)
  if (added.length) cabinetTemplateBindings.value.push(buildCabinetTemplateBinding({ ...template, id: templateKey }, added))
}

function getDefaultCustomTemplateName() {
  return [
    sceneForm.value.cabinet_name,
    sceneForm.value.scene_name,
    camera.value?.name
  ].find(value => String(value || '').trim()) || '自定义控制柜模板'
}

function refreshCustomCabinetTemplates(templates = null) {
  customCabinetTemplates.value = Array.isArray(templates)
    ? templates
    : loadCustomCabinetRoiTemplates()
}

function getExplicitCabinetTemplateCategory() {
  return String(
    sceneForm.value.cabinet_template_category ||
    camera.value?.config?.cabinet_template_category ||
    ''
  ).trim()
}

function getRoomCabinetTemplateCategory() {
  return String(sceneForm.value.room_type || camera.value?.config?.room_type || '').trim()
}

function getCurrentCabinetTemplateCategory() {
  return getExplicitCabinetTemplateCategory() || getRoomCabinetTemplateCategory()
}

function withCabinetTemplateCategory(template = {}) {
  const explicitCategory = getExplicitCabinetTemplateCategory()
  return {
    ...template,
    template_category: explicitCategory || template.template_category || getRoomCabinetTemplateCategory()
  }
}

function getSharedCabinetTemplateCategory(template = {}) {
  return getExplicitCabinetTemplateCategory() || template.template_category || getRoomCabinetTemplateCategory()
}

function buildCurrentCustomCabinetTemplate() {
  if (cabinetTemplateRoiCount.value <= 0) {
    return null
  }
  return buildCustomCabinetRoiTemplate({
    name: customCabinetTemplateName.value || getDefaultCustomTemplateName(),
    sourceCameraName: camera.value?.name || '',
    cabinetIdentity: normalizeCabinetIdentity(cabinetIdentity.value),
    ...getTemplateImageMetrics(),
    indicators: indicatorRois.value,
    meters: meterRois.value,
    switches: switchRois.value,
    waterLeakRois: waterLeakRois.value
  })
}

function saveCurrentCabinetTemplate() {
  const template = buildCurrentCustomCabinetTemplate()
  if (!template) {
    ElMessage.warning('保存模板前请先新增控制柜指示灯、仪表或开关 ROI。')
    return
  }

  try {
    const categorizedTemplate = withCabinetTemplateCategory(template)
    refreshCustomCabinetTemplates(saveCustomCabinetRoiTemplate(categorizedTemplate))
    selectedCustomCabinetTemplateId.value = template.id
    customCabinetTemplateName.value = template.name
    ElMessage.success(`${template.name}模板已保存。`)
  } catch (error) {
    ElMessage.error(error?.message || '自定义 ROI 模板保存失败。')
  }
}

function openCustomCabinetTemplateApplyPreview(template) {
  customCabinetTemplatePreviewSource.value = template
  customCabinetTemplatePreview.value = buildCustomCabinetTemplateApplyPreview(template, getTemplateImageMetrics())
  customCabinetTemplatePreviewVisible.value = true
}

function closeCustomCabinetTemplateApplyPreview() {
  customCabinetTemplatePreviewVisible.value = false
  customCabinetTemplatePreview.value = null
  customCabinetTemplatePreviewSource.value = null
}

async function confirmApplyCustomCabinetTemplate() {
  const template = customCabinetTemplatePreviewSource.value
  if (!template || customCabinetTemplatePreview.value?.has_blocking_issues) {
    return
  }
  const draft = buildCustomCabinetRoiTemplateDraft(template, {
    ...getTemplateImageMetrics(),
    idPrefix: template.id,
    startIndex: getCabinetTemplateStartIndex()
  })
  const addedRois = appendCabinetTemplateDraft(draft)
  if (addedRois.length) cabinetTemplateBindings.value.push(buildCabinetTemplateBinding(template, addedRois))
  templateCalibrationSession.value = {
    templateName: template.name || draft.name || 'ROI 模板',
    rois: addedRois,
    startedAt: new Date().toISOString()
  }
  closeCustomCabinetTemplateApplyPreview()
  if (addedRois.length > 0) {
    await startTemplateCalibrationPreview()
  }
}

function applySelectedCustomCabinetTemplate() {
  const template = selectedCustomCabinetTemplate.value
  if (!template) {
    return
  }
  openCustomCabinetTemplateApplyPreview(template)
}

async function startTemplateCalibrationPreview() {
  const started = await startPreview()
  if (started) {
    await recordCopilotWorkflowAction('run_roi_preview', {
      result: {
        roi_count: totalRoiCount.value,
        duration_seconds: previewDuration.value
      }
    })
    scrollToRoiConfigSection()
  }
}

function dismissTemplateCalibration() {
  templateCalibrationSession.value = null
}

async function saveTemplateCalibrationRois() {
  const saveState = templateCalibrationSaveState.value
  if (!saveState.canSave) {
    ElMessage.warning(saveState.message)
    return
  }

  templateCalibrationSaving.value = true
  try {
    const saved = await saveRois({
      successMessage: '控制柜 ROI 参数已保存，请继续逐点样本核对。'
    })
    if (saved && templateCalibrationSession.value) {
      templateCalibrationSession.value = {
        ...templateCalibrationSession.value,
        savedAt: new Date().toISOString()
      }
      await loadRoiResults({ silent: true })
    }
  } finally {
    templateCalibrationSaving.value = false
  }
}

function deleteSelectedCustomCabinetTemplate() {
  const template = selectedCustomCabinetTemplate.value
  if (!template) {
    return
  }
  refreshCustomCabinetTemplates(deleteCustomCabinetRoiTemplate(template.id))
  selectedCustomCabinetTemplateId.value = ''
  ElMessage.success(`${template.name}模板已删除。`)
}

function openExportCustomCabinetTemplateDialog() {
  const templates = selectedCustomCabinetTemplate.value
    ? [selectedCustomCabinetTemplate.value]
    : customCabinetTemplates.value
  if (templates.length === 0) {
    ElMessage.warning('导出前请先保存自定义 ROI 模板。')
    return
  }

  customCabinetTemplateTransferMode.value = 'export'
  customCabinetTemplateTransferText.value = exportCustomCabinetRoiTemplates(templates)
  customCabinetTemplateTransferVisible.value = true
}

function openImportCustomCabinetTemplateDialog() {
  customCabinetTemplateTransferMode.value = 'import'
  customCabinetTemplateTransferText.value = ''
  customCabinetTemplateTransferVisible.value = true
}

function openMeterPointerArchetypeTemplateDialog() {
  customCabinetTemplateTransferMode.value = 'export'
  customCabinetTemplateTransferText.value = exportMeterPointerArchetypeTemplate(toolbarMeterPointerArchetype.value)
  customCabinetTemplateTransferVisible.value = true
}

async function copyMeterPointerArchetypeTemplateJson() {
  const text = exportMeterPointerArchetypeTemplate(toolbarMeterPointerArchetype.value)
  try {
    if (navigator?.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      ElMessage.success('表型模板 JSON 已复制。')
      return
    }
  } catch (error) {
    void error
  }
  customCabinetTemplateTransferMode.value = 'export'
  customCabinetTemplateTransferText.value = text
  customCabinetTemplateTransferVisible.value = true
  ElMessage.warning('当前环境不支持直接复制，已打开模板 JSON。')
}

function submitCustomCabinetTemplateImport() {
  const result = importCustomCabinetRoiTemplates(customCabinetTemplateTransferText.value)
  if (!result.ok) {
    ElMessage.error(result.message)
    return
  }

  refreshCustomCabinetTemplates(result.templates)
  selectedCustomCabinetTemplateId.value = result.imported_ids[0] || ''
  customCabinetTemplateName.value = selectedCustomCabinetTemplate.value?.name || customCabinetTemplateName.value
  customCabinetTemplateTransferVisible.value = false
  ElMessage.success(result.message)
}

async function syncSharedCabinetTemplates() {
  customCabinetSharedLoading.value = true
  try {
    const response = await cabinetRoiTemplateApi.list(getCurrentCabinetTemplateCategory(), { query: cabinetTemplateQuery.value || undefined })
    const templates = Array.isArray(response?.items) ? response.items : []
    if (templates.length === 0) {
      ElMessage.info('未找到共享控制柜 ROI 模板。')
      return
    }

    const result = importCustomCabinetRoiTemplates({ templates })
    if (!result.ok) {
      ElMessage.error(result.message)
      return
    }
    refreshCustomCabinetTemplates(result.templates)
    selectedCustomCabinetTemplateId.value = result.imported_ids[0] || selectedCustomCabinetTemplateId.value
    customCabinetTemplateName.value = selectedCustomCabinetTemplate.value?.name || customCabinetTemplateName.value
    ElMessage.success(`已同步 ${result.imported} 个共享模板。`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '共享 ROI 模板同步失败。')
  } finally {
    customCabinetSharedLoading.value = false
  }
}

async function saveCustomCabinetTemplateToSharedLibrary() {
  const template = selectedCustomCabinetTemplate.value || buildCurrentCustomCabinetTemplate()
  if (!template) {
    ElMessage.warning('共享前请先保存或选择一个自定义 ROI 模板。')
    return
  }

  customCabinetSharedSaving.value = true
  try {
    const saved = await cabinetRoiTemplateApi.save(withCabinetTemplateCategory({
      ...template, cabinet_identity: normalizeCabinetIdentity(cabinetIdentity.value)
    }))
    const result = importCustomCabinetRoiTemplates({ templates: [saved] })
    refreshCustomCabinetTemplates(result.ok ? result.templates : loadCustomCabinetRoiTemplates())
    selectedCustomCabinetTemplateId.value = saved.id
    customCabinetTemplateName.value = saved.name || template.name
    ElMessage.success(`${saved.name || template.name}已共享。`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '共享 ROI 模板保存失败。')
  } finally {
    customCabinetSharedSaving.value = false
  }
}

async function renameSharedCabinetTemplate() {
  const template = selectedCustomCabinetTemplate.value
  if (!template) {
    ElMessage.warning('重命名前请先选择自定义 ROI 模板。')
    return
  }
  const name = String(customCabinetTemplateName.value || template.name || '').trim()
  if (!name) {
    ElMessage.warning('请输入模板名称。')
    return
  }

  customCabinetSharedUpdating.value = true
  try {
    const updated = await cabinetRoiTemplateApi.update(template.id, {
      name,
      template_category: getSharedCabinetTemplateCategory(template),
      cabinet_identity: normalizeCabinetIdentity(cabinetIdentity.value)
    })
    const result = importCustomCabinetRoiTemplates({ templates: [updated] })
    refreshCustomCabinetTemplates(result.ok ? result.templates : loadCustomCabinetRoiTemplates())
    selectedCustomCabinetTemplateId.value = updated.id
    customCabinetTemplateName.value = updated.name || name
    ElMessage.success(`${updated.name || name}的共享资料已更新。`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '共享 ROI 模板资料更新失败。')
  } finally {
    customCabinetSharedUpdating.value = false
  }
}

async function deleteSharedCabinetTemplate() {
  const template = selectedCustomCabinetTemplate.value
  if (!template) {
    ElMessage.warning('删除前请先选择自定义 ROI 模板。')
    return
  }

  customCabinetSharedDeleting.value = true
  try {
    await cabinetRoiTemplateApi.delete(template.id)
    refreshCustomCabinetTemplates(deleteCustomCabinetRoiTemplate(template.id))
    selectedCustomCabinetTemplateId.value = ''
    customCabinetTemplateName.value = ''
    ElMessage.success(`${template.name}已从共享模板删除。`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '共享 ROI 模板删除失败。')
  } finally {
    customCabinetSharedDeleting.value = false
  }
}

function resetLiveAvailability() {
  liveAvailability.value = {
    snapshotUnavailable: false,
    statsUnavailable: false
  }
}

function isPersistedWaterLeakRoi(roi) {
  if (!roi?.id) {
    return false
  }
  return (camera.value?.rois || []).some(item => item?.type === 'water_leak' && item.id === roi.id)
}

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max)
}

function getImagePoint(event) {
  const target = event?.target
  if (!target || !target.naturalWidth || !target.naturalHeight) {
    return null
  }

  const rect = target.getBoundingClientRect()
  const scaleX = target.naturalWidth / rect.width
  const scaleY = target.naturalHeight / rect.height
  const x = clamp((event.clientX - rect.left) * scaleX, 0, target.naturalWidth)
  const y = clamp((event.clientY - rect.top) * scaleY, 0, target.naturalHeight)
  return { x, y }
}

function buildRect(start, end) {
  const x1 = Math.min(start.x, end.x)
  const y1 = Math.min(start.y, end.y)
  const x2 = Math.max(start.x, end.x)
  const y2 = Math.max(start.y, end.y)
  return { x: x1, y: y1, width: x2 - x1, height: y2 - y1 }
}

function onDrawMouseDown(event) {
  if ((!drawMode.value && !digitalDisplayCropDrawMode.value) || !snapshotSrc.value) {
    return
  }

  const point = getImagePoint(event)
  if (!point) {
    return
  }

  dragStart.value = point
  currentRect.value = { x: point.x, y: point.y, width: 0, height: 0 }
}

function onDrawMouseMove(event) {
  if (digitalDisplayCropDrag.value) {
    updateDigitalDisplayCropDrag(event)
    return
  }
  if (!dragStart.value) {
    return
  }

  const point = getImagePoint(event)
  if (!point) {
    return
  }

  currentRect.value = buildRect(dragStart.value, point)
}

function onDrawMouseUp(event) {
  if (digitalDisplayCropDrag.value) {
    finishDigitalDisplayCropDrag(event)
    return
  }
  if (!dragStart.value) {
    return
  }

  const point = getImagePoint(event)
  dragStart.value = null

  if (!point) {
    currentRect.value = null
    return
  }

  const rect = buildRect(currentRect.value || point, point)
  currentRect.value = null

  if (rect.width <= 0 || rect.height <= 0) {
    return
  }

  if (digitalDisplayCropDrawMode.value) {
    applyDigitalDisplayCropRect(rect)
    digitalDisplayCropDrawMode.value = false
    drawMode.value = false
    return
  }

  const currentRois = getRoiCollection(roiType.value)
  const draft = createRoiDraft(roiType.value, rect, currentRois.length)
  currentRois.push(draft)
  selectedRoiId.value = draft.id
}

function removeRoi(roiId) {
  const entry = findCameraDetailRoiById({
    roiId,
    ...getAllRoiCollections()
  })
  if (!entry?.roi_type) {
    return
  }

  const collection = getRoiCollection(entry.roi_type)
  const index = collection.findIndex(item => item.id === roiId)
  if (index < 0) {
    return
  }

  collection.splice(index, 1)
  if (roiId === selectedRoiId.value) {
    const remaining = buildCameraDetailRoiList({
      kind: roiType.value,
      showAll: showAllRois.value,
      ...getAllRoiCollections()
    })
    selectedRoiId.value = remaining[Math.max(0, index - 1)]?.id || ''
  }
}

function onSnapshotLoad(event) {
  const target = event?.target
  if (!target) {
    return
  }

  const rect = target.getBoundingClientRect()
  imageMetrics.value = {
    displayWidth: rect.width,
    displayHeight: rect.height,
    naturalWidth: target.naturalWidth,
    naturalHeight: target.naturalHeight
  }
}

function getRectStyle(roi) {
  const metrics = imageMetrics.value
  if (!metrics.naturalWidth || !metrics.displayWidth) {
    return {}
  }

  const scaleX = metrics.displayWidth / metrics.naturalWidth
  const scaleY = metrics.displayHeight / metrics.naturalHeight
  return {
    left: `${roi.x * scaleX}px`,
    top: `${roi.y * scaleY}px`,
    width: `${roi.width * scaleX}px`,
    height: `${roi.height * scaleY}px`
  }
}

function getOverlayStyle(roi) {
  const selected = selectedRoiId.value === roi.roi_id
  const borderColor = getSeverityBorderColor(roi.severity)

  return {
    ...getRectStyle(roi),
    borderColor,
    backgroundColor: getSeverityFillColor(roi.severity),
    boxShadow: selected ? `0 0 0 2px rgba(255,255,255,0.9), 0 0 18px ${borderColor}` : `0 0 0 1px rgba(255,255,255,0.35)`,
    zIndex: selected ? 2 : 1
  }
}

function getDraftOverlayStyle(roi) {
  return getRectStyle(roi)
}

function getDigitalDisplayCropOverlayStyle(roi) {
  return {
    ...getRectStyle(roi),
    borderColor: '#f59e0b',
    backgroundColor: 'rgba(245, 158, 11, 0.14)',
    boxShadow: '0 0 0 1px rgba(255,255,255,0.65), 0 0 16px rgba(245, 158, 11, 0.45)',
    zIndex: 3,
    pointerEvents: 'none'
  }
}

function startDigitalDisplayCropDraw() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type !== 'digital') {
    return
  }
  digitalDisplayCropDrawMode.value = true
  drawMode.value = true
}

function resetDigitalDisplayCrop() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type !== 'digital') {
    return
  }
  roi.digital_display_crop_x = 0
  roi.digital_display_crop_y = 0
  roi.digital_display_crop_width = 1
  roi.digital_display_crop_height = 1
}

function clampDigitalDisplayCrop() {
  const roi = selectedRoiDraft.value
  if (!roi) {
    return
  }
  const x = Number(roi.digital_display_crop_x ?? 0)
  const y = Number(roi.digital_display_crop_y ?? 0)
  const width = Number(roi.digital_display_crop_width ?? 1)
  const height = Number(roi.digital_display_crop_height ?? 1)

  roi.digital_display_crop_x = Number(Math.max(0, Math.min(0.99, x)).toFixed(4))
  roi.digital_display_crop_y = Number(Math.max(0, Math.min(0.99, y)).toFixed(4))
  roi.digital_display_crop_width = Number(Math.max(0.01, Math.min(1 - roi.digital_display_crop_x, width)).toFixed(4))
  roi.digital_display_crop_height = Number(Math.max(0.01, Math.min(1 - roi.digital_display_crop_y, height)).toFixed(4))
}

function nudgeDigitalDisplayCrop(field, delta) {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type !== 'digital') {
    return
  }
  if (field === 'left') {
    roi.digital_display_crop_x = Number((Number(roi.digital_display_crop_x ?? 0) + delta).toFixed(4))
  } else if (field === 'top') {
    roi.digital_display_crop_y = Number((Number(roi.digital_display_crop_y ?? 0) + delta).toFixed(4))
  } else if (field === 'width') {
    roi.digital_display_crop_width = Number((Number(roi.digital_display_crop_width ?? 1) + delta).toFixed(4))
  } else if (field === 'height') {
    roi.digital_display_crop_height = Number((Number(roi.digital_display_crop_height ?? 1) + delta).toFixed(4))
  }
  clampDigitalDisplayCrop()
}

function startDigitalDisplayCropMove(event) {
  const roi = selectedRoiDraft.value
  const overlay = digitalDisplayCropOverlay.value
  if (!roi || !overlay) {
    return
  }
  const point = getImagePoint(event)
  if (!point) {
    return
  }
  digitalDisplayCropDrag.value = {
    mode: 'move',
    handle: '',
    startPoint: point,
    startRect: { ...overlay },
    roiRect: {
      x: Number(roi.x ?? 0),
      y: Number(roi.y ?? 0),
      width: Number(roi.width ?? 0),
      height: Number(roi.height ?? 0)
    }
  }
}

function startDigitalDisplayCropResize(handle, event) {
  const roi = selectedRoiDraft.value
  const overlay = digitalDisplayCropOverlay.value
  if (!roi || !overlay) {
    return
  }
  const point = getImagePoint(event)
  if (!point) {
    return
  }
  digitalDisplayCropDrag.value = {
    mode: 'resize',
    handle,
    startPoint: point,
    startRect: { ...overlay },
    roiRect: {
      x: Number(roi.x ?? 0),
      y: Number(roi.y ?? 0),
      width: Number(roi.width ?? 0),
      height: Number(roi.height ?? 0)
    }
  }
}

function updateDigitalDisplayCropDrag(event) {
  const state = digitalDisplayCropDrag.value
  const point = getImagePoint(event)
  if (!state || !point) {
    return
  }

  const dx = point.x - state.startPoint.x
  const dy = point.y - state.startPoint.y
  const minSize = 8
  let nextRect = { ...state.startRect }

  if (state.mode === 'move') {
    nextRect.x = state.startRect.x + dx
    nextRect.y = state.startRect.y + dy
  } else {
    const left = state.startRect.x
    const top = state.startRect.y
    const right = state.startRect.x + state.startRect.width
    const bottom = state.startRect.y + state.startRect.height
    let nextLeft = left
    let nextTop = top
    let nextRight = right
    let nextBottom = bottom

    if (state.handle.includes('n')) {
      nextTop = Math.min(bottom - minSize, top + dy)
    }
    if (state.handle.includes('s')) {
      nextBottom = Math.max(top + minSize, bottom + dy)
    }
    if (state.handle.includes('w')) {
      nextLeft = Math.min(right - minSize, left + dx)
    }
    if (state.handle.includes('e')) {
      nextRight = Math.max(left + minSize, right + dx)
    }

    nextRect = {
      x: nextLeft,
      y: nextTop,
      width: nextRight - nextLeft,
      height: nextBottom - nextTop
    }
  }

  const roiRight = state.roiRect.x + state.roiRect.width
  const roiBottom = state.roiRect.y + state.roiRect.height
  nextRect.x = Math.max(state.roiRect.x, Math.min(nextRect.x, roiRight - minSize))
  nextRect.y = Math.max(state.roiRect.y, Math.min(nextRect.y, roiBottom - minSize))
  nextRect.width = Math.max(minSize, Math.min(nextRect.width, roiRight - nextRect.x))
  nextRect.height = Math.max(minSize, Math.min(nextRect.height, roiBottom - nextRect.y))

  applyDigitalDisplayCropRect(nextRect)
}

function finishDigitalDisplayCropDrag(event) {
  if (event) {
    updateDigitalDisplayCropDrag(event)
  }
  digitalDisplayCropDrag.value = null
}

function applyDigitalDisplayCropRect(rect) {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type !== 'digital') {
    return
  }
  const roiX = Number(roi.x ?? 0)
  const roiY = Number(roi.y ?? 0)
  const roiWidth = Number(roi.width ?? 0)
  const roiHeight = Number(roi.height ?? 0)
  if (roiWidth <= 0 || roiHeight <= 0) {
    return
  }

  const cropX = Math.max(0, Math.min(roiWidth, rect.x - roiX))
  const cropY = Math.max(0, Math.min(roiHeight, rect.y - roiY))
  const cropRight = Math.max(cropX + 1, Math.min(roiWidth, rect.x + rect.width - roiX))
  const cropBottom = Math.max(cropY + 1, Math.min(roiHeight, rect.y + rect.height - roiY))

  roi.digital_display_crop_x = Number((cropX / roiWidth).toFixed(4))
  roi.digital_display_crop_y = Number((cropY / roiHeight).toFixed(4))
  roi.digital_display_crop_width = Number(((cropRight - cropX) / roiWidth).toFixed(4))
  roi.digital_display_crop_height = Number(((cropBottom - cropY) / roiHeight).toFixed(4))
  clampDigitalDisplayCrop()
}

function buildRoiPayloadDraft() {
  return {
    indicators: buildCameraDetailRoiPayload(indicatorRois.value, 'indicator'),
    meters: buildCameraDetailRoiPayload(meterRois.value, 'meter'),
    switches: buildCameraDetailRoiPayload(switchRois.value, 'switch'),
    water_leak_rois: buildCameraDetailRoiPayload(waterLeakRois.value, 'water_leak')
  }
}

function getAlarmRuleConditionOptions() {
  return alarmRuleConditionOptions[selectedRoiKind.value] || []
}

function buildCopilotPayload(extra = {}) {
  return {
    message: copilotMessage.value.trim(),
    camera_id: String(route.params.id || ''),
    ...extra
  }
}

async function loadCopilotTemplates() {
  if (copilotTemplateItems.value.length > 0 || copilotTemplatesLoading.value) {
    return
  }

  copilotTemplatesLoading.value = true
  try {
    const response = await copilotApi.templates()
    if (response?.settings && typeof response.settings === 'object') {
      copilotSettings.value = {
        ...copilotSettings.value,
        ...response.settings
      }
      if (!copilotSettings.value.persist_enabled) {
        copilotEnablePersist.value = false
      }
    }
    copilotTemplateItems.value = Array.isArray(response?.items) ? response.items : []
  } catch (error) {
    ElMessage.error(getCopilotErrorMessage(error, 'Copilot 示例模板加载失败。'))
  } finally {
    copilotTemplatesLoading.value = false
  }
}

function applyCopilotTemplate(text) {
  copilotMessage.value = String(text || '').trim()
  copilotDryRunResult.value = null
  copilotPreparedResult.value = null
  copilotWorkflowResult.value = null
}

function openCopilotDialog() {
  copilotDialogVisible.value = true
  copilotPreparedResult.value = null
  copilotWorkflowResult.value = null
  loadCopilotTemplates()
  loadCopilotWorkflowHistory()
  if (!copilotMessage.value.trim()) {
    const room = getDisplayRoomName(camera.value?.room) || '设备房'
    copilotMessage.value = `帮我监测${room}温度表，超过 35 度报警`
  }
}

function getCopilotErrorMessage(error, fallback) {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string') {
    return detail
  }
  if (detail?.message) {
    return detail.message
  }
  return error?.message || fallback
}

async function submitCopilotDryRun() {
  if (!copilotMessage.value.trim()) {
    ElMessage.warning('请输入 Copilot 需求。')
    return
  }

  copilotSubmitting.value = true
  copilotPreparedResult.value = null
  try {
    copilotDryRunResult.value = await copilotApi.execute(buildCopilotPayload({ dry_run: true }))
    copilotWorkflowResult.value = null
    ElMessage.success('Copilot 预览已生成，未写入 ROI 配置。')
  } catch (error) {
    ElMessage.error(getCopilotErrorMessage(error, 'Copilot 预览生成失败。'))
  } finally {
    copilotSubmitting.value = false
  }
}

async function submitCopilotWorkflow() {
  if (!copilotMessage.value.trim()) {
    ElMessage.warning('请输入 Copilot 需求。')
    return
  }

  copilotWorkflowSubmitting.value = true
  try {
    copilotWorkflowResult.value = await copilotApi.createWorkflow(buildCopilotPayload())
    await loadCopilotWorkflowHistory({ force: true })
    ElMessage.success('Copilot 工作流计划已生成。')
  } catch (error) {
    ElMessage.error(getCopilotErrorMessage(error, 'Copilot 工作流生成失败。'))
  } finally {
    copilotWorkflowSubmitting.value = false
  }
}

async function loadCopilotWorkflowHistory(options = {}) {
  if (copilotWorkflowHistoryLoading.value) {
    return
  }
  if (!options.force && copilotWorkflowHistoryItems.value.length > 0) {
    return
  }
  copilotWorkflowHistoryLoading.value = true
  try {
    const response = await copilotApi.workflows(String(route.params.id || ''))
    copilotWorkflowHistoryItems.value = Array.isArray(response?.items) ? response.items.slice(0, 5) : []
  } catch (error) {
    ElMessage.warning(getCopilotErrorMessage(error, 'Copilot workflow history load failed.'))
  } finally {
    copilotWorkflowHistoryLoading.value = false
  }
}

async function loadCopilotWorkflowDetail(workflowId) {
  const id = String(workflowId || '').trim()
  if (!id) {
    return
  }
  copilotWorkflowActionSubmitting.value = {
    ...copilotWorkflowActionSubmitting.value,
    [id]: true
  }
  try {
    copilotWorkflowResult.value = await copilotApi.workflow(id)
    copilotDryRunResult.value = null
    copilotPreparedResult.value = null
    if (copilotWorkflowResult.value?.message) {
      copilotMessage.value = copilotWorkflowResult.value.message
    }
    ElMessage.success('Copilot workflow loaded.')
  } catch (error) {
    ElMessage.error(getCopilotErrorMessage(error, 'Copilot workflow load failed.'))
  } finally {
    const next = { ...copilotWorkflowActionSubmitting.value }
    delete next[id]
    copilotWorkflowActionSubmitting.value = next
  }
}

async function openCopilotWorkflowFromRoute() {
  const workflowId = String(route.query.copilotWorkflowId || '').trim()
  if (!workflowId) {
    return
  }
  copilotDialogVisible.value = true
  await Promise.all([
    loadCopilotTemplates(),
    loadCopilotWorkflowHistory({ force: true })
  ])
  await loadCopilotWorkflowDetail(workflowId)
}

async function startCopilotWorkflowPreview() {
  if (!totalRoiCount.value) {
    ElMessage.warning('请先导入工作流 ROI 草稿。')
    return
  }
  const started = await startPreview()
  if (started) {
    ElMessage.success('工作流 ROI 预览已启动，请观察运行时结果后再保存。')
  }
}

function isCopilotWorkflowActionSubmitting(actionKey) {
  return Boolean(copilotWorkflowActionSubmitting.value?.[actionKey])
}

function hasCopilotWorkflowAction(actionKey) {
  return (copilotWorkflowResult.value?.next_actions || []).some(action => action?.key === actionKey)
}

function isCopilotWorkflowActionDone(actionKey) {
  const actionState = copilotWorkflowResult.value?.action_state || {}
  if (actionState?.[actionKey]?.status === 'done') {
    return true
  }
  return Boolean((copilotWorkflowResult.value?.next_actions || []).find(action => (
    action?.key === actionKey && action?.status === 'done'
  )))
}

async function recordCopilotWorkflowAction(actionKey, payload = {}) {
  const workflowId = copilotWorkflowResult.value?.workflow_id
  if (!workflowId || !actionKey) {
    return false
  }
  if (!hasCopilotWorkflowAction(actionKey)) {
    return false
  }
  copilotWorkflowActionSubmitting.value = {
    ...copilotWorkflowActionSubmitting.value,
    [actionKey]: true
  }
  try {
    copilotWorkflowResult.value = await copilotApi.recordWorkflowAction(workflowId, actionKey, {
      status: payload.status || 'done',
      note: payload.note || '',
      result: payload.result || {}
    })
    await loadCopilotWorkflowHistory({ force: true })
    return true
  } catch (error) {
    ElMessage.warning(getCopilotErrorMessage(error, 'Copilot workflow action sync failed.'))
    return false
  } finally {
    const next = { ...copilotWorkflowActionSubmitting.value }
    delete next[actionKey]
    copilotWorkflowActionSubmitting.value = next
  }
}

async function generateCopilotWorkflowAcceptanceReport() {
  const ok = await recordCopilotWorkflowAction('write_acceptance_report')
  if (ok) {
    const reportId = copilotWorkflowResult.value?.action_state?.write_acceptance_report?.result?.report_id
    ElMessage.success(reportId ? `验收报告已生成：${reportId}` : '验收报告已生成。')
  }
}

async function submitCopilotPreparedReport() {
  if (!canUseCopilotPersist.value) {
    ElMessage.warning('当前环境未开启 Copilot 真实落库。')
    return
  }
  if (!copilotDryRunResult.value?.apply_token) {
    ElMessage.warning('请先生成 Copilot 预览。')
    return
  }

  copilotPreparedSubmitting.value = true
  try {
    copilotPreparedResult.value = await copilotApi.execute(buildCopilotPayload({
      dry_run: false,
      confirm_apply: true,
      apply_token: copilotDryRunResult.value.apply_token,
      mode: 'append_only',
      enable_persist: copilotEnablePersist.value
    }))
    if (copilotPreparedResult.value?.persist_enabled) {
      ElMessage.success('Copilot 已完成受控落库。')
      await refreshDetail()
    } else {
      ElMessage.success('确认报告已生成，仍未写入 ROI 配置。')
    }
  } catch (error) {
    ElMessage.error(getCopilotErrorMessage(error, 'Copilot 确认报告生成失败。'))
  } finally {
    copilotPreparedSubmitting.value = false
  }
}

function getCopilotPlanStatusType(status) {
  const map = { ready: 'success', needs_input: 'warning' }
  return map[status] || 'info'
}

function getCopilotPlanStatusText(status) {
  const map = { ready: '可预览', needs_input: '需补充' }
  return map[status] || status || '-'
}

function getCopilotWorkflowStatusType(status) {
  const map = {
    ready: 'success',
    in_progress: 'warning',
    deployed: 'success',
    accepted: 'success',
    action_failed: 'danger',
    needs_input: 'warning'
  }
  return map[status] || 'info'
}

function getCopilotWorkflowStatusText(status) {
  const map = {
    ready: '可推进',
    in_progress: '进行中',
    deployed: '已部署',
    accepted: '已生成验收',
    action_failed: '动作失败',
    needs_input: '需补充'
  }
  return map[status] || status || '-'
}

function getCopilotWorkflowStageType(status) {
  const map = {
    done: 'success',
    in_progress: 'warning',
    failed: 'danger',
    pending: 'info',
    manual_pending: 'warning',
    needs_input: 'danger',
    skipped: 'info'
  }
  return map[status] || 'info'
}

function getCopilotWorkflowStageText(status) {
  if (status === 'in_progress') {
    return '进行中'
  }
  if (status === 'failed') {
    return '失败'
  }
  const map = {
    done: '完成',
    pending: '待执行',
    manual_pending: '待人工',
    needs_input: '需补充',
    skipped: '跳过'
  }
  return map[status] || status || '-'
}

function getCopilotDiffCount(result, key) {
  return Array.isArray(result?.diff_preview?.[key]) ? result.diff_preview[key].length : 0
}

function getCopilotImpactSummaryRows(result) {
  const summary = result?.diff_preview?.impact_summary || {}
  return [
    { key: 'append', label: '将新增', value: summary.append_count ?? 0 },
    { key: 'skip', label: '将跳过', value: summary.skip_count ?? 0 },
    { key: 'replace', label: '待替换', value: summary.replace_count ?? 0 },
    { key: 'conflict', label: '冲突项', value: summary.conflict_count ?? 0 },
    { key: 'blocking', label: '阻断项', value: summary.blocking_count ?? 0 },
    { key: 'confirmation', label: '需确认', value: summary.requires_confirmation_count ?? 0 },
    { key: 'active-rules', label: '已有启用规则', value: summary.existing_active_rule_count ?? 0 },
    { key: 'write', label: '真实写入', value: result?.will_write ? '是' : '否' }
  ]
}

function getCopilotDiffRows(result) {
  const diff = result?.diff_preview || {}
  const groups = [
    { key: 'append', statusText: '新增', tagType: 'success' },
    { key: 'skip', statusText: '跳过', tagType: 'warning' },
    { key: 'conflicts', statusText: '冲突', tagType: 'danger' }
  ]
  return groups.flatMap(group => (
    Array.isArray(diff[group.key])
      ? diff[group.key].map((row, index) => ({
        key: `${group.key}-${row.collection || row.code || 'row'}-${row.id || row.name || index}`,
        name: row.name || row.id || row.code || '未命名 ROI',
        detail: `${getRoiTypeText(row.roi_type)} / ${row.reason || '-'}`,
        message: row.message || '',
        badges: [
          row.blocking ? { text: '阻断', type: 'danger' } : null,
          row.requires_confirmation ? { text: '需确认', type: 'warning' } : null,
          row.existing_active_rule_count ? { text: `已有启用规则 ${row.existing_active_rule_count}`, type: 'info' } : null
        ].filter(Boolean),
        statusText: group.statusText,
        tagType: group.tagType
      }))
      : []
  ))
}

function syncSwitchStatesText(roi) {
  if (!roi) {
    return
  }
  roi.states_text = JSON.stringify(Array.isArray(roi.states) ? roi.states : [], null, 2)
}

function syncSelectedSwitchStatesText() {
  syncSwitchStatesText(selectedRoiDraft.value)
}

function syncSelectedRoiFieldCalibrationDraft() {
  const roi = selectedRoiDraft.value
  const kind = selectedRoiKind.value || 'indicator'
  selectedRoiFieldCalibrationDraft.value = buildFieldCalibrationDraft(kind, roi || {})
}

function applyPointCalibrationDraft(proposal) {
  if (!selectedRoiDraft.value || !['indicator', 'meter'].includes(selectedRoiKind.value)) return
  Object.assign(selectedRoiDraft.value, proposal)
  syncSelectedRoiFieldCalibrationDraft()
  ElMessage.success('样本标定建议已写入草稿。保存 ROI 后，请重新采样核对。')
}

function openVerificationPoint(point) {
  roiType.value = point.roi_kind
  showAllRois.value = true
  selectRoi(point.roi_id, true)
}

function applySelectedRoiFieldCalibrationDraft() {
  const roi = selectedRoiDraft.value
  if (!roi) {
    ElMessage.warning('请先选择一个 ROI。')
    return
  }
  Object.assign(roi, applyFieldCalibrationToRoi(roi, selectedRoiKind.value, selectedRoiFieldCalibrationDraft.value))
  if (selectedRoiKind.value === 'switch') {
    syncSwitchStatesText(roi)
  }
  ElMessage.success('参数已写入 ROI 草稿；保存后请继续逐点样本核对。')
}

function cloneDraftAlarmRules(rules = []) {
  return Array.isArray(rules) ? rules.map(rule => ({ ...rule })) : []
}

function applyIndicatorPreset(preset) {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'indicator') {
    return
  }
  const draft = getCabinetIndicatorPreset(preset)
  roi.name = draft.name
  roi.on_meaning = draft.on_meaning
  roi.off_meaning = draft.off_meaning
  roi.blink_meaning = draft.blink_meaning
  roi.normal_state = draft.normal_state
  roi.alarm_severity = draft.alarm_severity
  roi.alarm_rules = cloneDraftAlarmRules(draft.alarm_rules)
}

function applyMeterPreset(preset) {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter') {
    return
  }
  Object.assign(roi, applyCabinetMeterPreset(roi, preset))
}

function applyPointerBackendRecommendation(recommendation) {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter') {
    return
  }
  Object.assign(roi, applyMeterPointerBackendRecommendation(roi, recommendation))
}

function applySelectedMeterPointerArchetype() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type === 'digital') {
    return
  }
  Object.assign(roi, applyMeterPointerBackendRecommendation(roi, selectedMeterPointerArchetype.value))
}

function applyToolbarMeterPointerArchetype() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type === 'digital') {
    ElMessage.warning('请先选中一个模拟表 ROI。')
    return
  }
  Object.assign(roi, applyMeterPointerBackendRecommendation(roi, toolbarMeterPointerArchetype.value))
  selectedMeterPointerArchetype.value = toolbarMeterPointerArchetype.value
}

function generateAnalogScaleCalibrationPoints() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type === 'digital') {
    return
  }
  const points = buildAnalogMeterScaleCalibrationPoints(roi)
  if (points.length < 2) {
    ElMessage.warning('请先填写起止角、大格数和每大格值。')
    return
  }
  roi.angle_calibration_points = points
  roi.angle_calibration_origin = null
  roi.angle_calibration_outside_policy = 'clamp'
  const lastPoint = points[points.length - 1]
  if (lastPoint && Number.isFinite(Number(lastPoint.value))) {
    roi.scale_max = Number(lastPoint.value)
  }
  ElMessage.success(`已生成 ${points.length} 个标定点。`)
}

function applyDigitalOcrRecommendation(recommendation) {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'meter') {
    return
  }
  Object.assign(roi, applyMeterDigitalOcrRecommendation(roi, recommendation))
}

function applySwitchStatePreset(preset) {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'switch') {
    return
  }
  roi.states = getSwitchStatePreset(preset)
  if (!roi.normal_state || !roi.states.some(state => state.code === roi.normal_state)) {
    roi.normal_state = roi.states[0]?.code || ''
  }
  syncSwitchStatesText(roi)
}

function addSwitchState() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'switch') {
    return
  }
  if (!Array.isArray(roi.states)) {
    roi.states = []
  }
  roi.states.push({
    code: `state_${roi.states.length + 1}`,
    label: `档位 ${roi.states.length + 1}`,
    angle: 0
  })
  if (!roi.normal_state) {
    roi.normal_state = roi.states[0]?.code || ''
  }
  syncSwitchStatesText(roi)
}

function removeSwitchState(index) {
  const roi = selectedRoiDraft.value
  if (!roi || !Array.isArray(roi.states)) {
    return
  }
  const removed = roi.states.splice(index, 1)[0]
  if (removed?.code && roi.normal_state === removed.code) {
    roi.normal_state = roi.states[0]?.code || ''
  }
  syncSwitchStatesText(roi)
}

function getAlarmRuleStateOptions() {
  const options = []
  const seen = new Set()
  const addOption = (value, label) => {
    const normalized = String(value || '').trim()
    if (!normalized || seen.has(normalized)) {
      return
    }
    seen.add(normalized)
    options.push({ value: normalized, label: label || normalized })
  }

  if (selectedRoiKind.value === 'indicator') {
    addOption('on', '亮')
    addOption('off', '灭')
    addOption('blink', '闪烁')
    addOption('unavailable', '不可用')
    return options
  }

  if (selectedRoiKind.value === 'switch') {
    const switchStates = selectedRoiDraft.value?.states || []
    switchStates.forEach(state => {
      addOption(state.code, state.label || state.code)
    })
    addOption(selectedRoiDraft.value?.normal_state, selectedRoiDraft.value?.normal_state)
    const fallbackStates = [
      ['auto', '自动'],
      ['manual', '手动'],
      ['stop', '停止'],
      ['on', '开'],
      ['off', '关'],
      ['unavailable', '不可用']
    ]
    fallbackStates.forEach(([value, label]) => addOption(value, label))
  }

  return options
}

function isStateAlarmRule(rule) {
  return ['state_is', 'state_not'].includes(rule?.condition)
}

function isThresholdAlarmRule(rule) {
  return ['value_gt', 'value_lt'].includes(rule?.condition)
}

function isRangeAlarmRule(rule) {
  return rule?.condition === 'value_outside_range'
}

function normalizeAlarmRuleCondition(rule) {
  if (!rule) {
    return
  }
  if (isStateAlarmRule(rule) && !rule.state) {
    rule.state = selectedRoiKind.value === 'indicator' ? 'on' : 'stop'
  }
  if (isThresholdAlarmRule(rule) && rule.threshold === undefined) {
    rule.threshold = null
  }
  if (isRangeAlarmRule(rule)) {
    if (rule.min === undefined) {
      rule.min = null
    }
    if (rule.max === undefined) {
      rule.max = null
    }
  }
}

function addAlarmRule() {
  const roi = selectedRoiDraft.value
  if (!roi || !canConfigureAlarmRules.value) {
    return
  }
  if (!Array.isArray(roi.alarm_rules)) {
    roi.alarm_rules = []
  }
  roi.alarm_rules.push(buildDefaultAlarmRule(selectedRoiKind.value, roi.alarm_rules.length + 1))
}

function addRecommendedAlarmRule() {
  const roi = selectedRoiDraft.value
  if (!roi || !canConfigureAlarmRules.value) {
    return
  }
  if (!Array.isArray(roi.alarm_rules)) {
    roi.alarm_rules = []
  }
  roi.alarm_rules.push(buildRecommendedCabinetAlarmRule(selectedRoiKind.value, roi, roi.alarm_rules.length + 1))
}

function addUnreadableAlarmRule() {
  const roi = selectedRoiDraft.value
  if (!roi || !canConfigureAlarmRules.value) {
    return
  }
  if (!Array.isArray(roi.alarm_rules)) {
    roi.alarm_rules = []
  }
  roi.alarm_rules.push(buildUnreadableCabinetAlarmRule(selectedRoiKind.value, roi, roi.alarm_rules.length + 1))
}

function applyRecommendedRulesToMissingRois() {
  const missingRows = cabinetAlarmRuleCoverage.value.rows.filter(row => row.status === 'missing')
  let applied = 0
  missingRows.forEach(row => {
    const roi = getRoiCollection(row.roi_type).find(item => item.id === row.roi_id)
    if (!roi) {
      return
    }
    if (!Array.isArray(roi.alarm_rules)) {
      roi.alarm_rules = []
    }
    roi.alarm_rules.push(buildRecommendedCabinetAlarmRule(row.roi_type, roi, roi.alarm_rules.length + 1))
    applied += 1
  })

  if (applied > 0) {
    const firstRow = missingRows[0]
    if (firstRow?.roi_id) {
      selectRoi(firstRow.roi_id, true)
    }
    ElMessage.success(`Applied recommended rules to ${applied} ROI${applied === 1 ? '' : 's'}.`)
  }
}

function applySelectedTemplateAlarmRules() {
  const template = selectedCustomCabinetTemplate.value
  if (!template) {
    ElMessage.warning('Select a custom or shared cabinet template before applying template rules.')
    return
  }

  const result = applyCabinetTemplateAlarmRulesToRois({
    template,
    indicators: indicatorRois.value,
    meters: meterRois.value,
    switches: switchRois.value
  })
  indicatorRois.value = result.indicators
  meterRois.value = result.meters
  switchRois.value = result.switches

  const firstApplied = result.rows.find(row => row.status === 'applied')
  if (firstApplied?.roi_id) {
    selectRoi(firstApplied.roi_id, true)
  }

  if (result.counts.applied > 0) {
    ElMessage.success(result.message)
  } else {
    ElMessage.info(result.message)
  }
}

function removeAlarmRule(index) {
  const roi = selectedRoiDraft.value
  if (!roi || !Array.isArray(roi.alarm_rules)) {
    return
  }
  roi.alarm_rules.splice(index, 1)
  if (roi.alarm_rules.length === 0) {
    roi.alarm_rules.push(buildDefaultAlarmRule(selectedRoiKind.value))
  }
}

function applyRoiResults(items = [], transportAgeSeconds = 0) {
  const receivedAt = performance.now()
  const elapsed = Math.max(0, (receivedAt - roiReceivedMonotonic.value) / 1000)
  const previousById = new Map(receivedRoiResults.value.map(item => [item.roi_id, item]))
  receivedRoiResults.value = items.map(item => mergeRoiResultReceipt(item, previousById.get(item.roi_id), elapsed, transportAgeSeconds))
  roiReceivedMonotonic.value = receivedAt
  roiFreshnessClock.value = roiReceivedMonotonic.value

  if (!roiResults.value.length) {
    const selectedExists = Boolean(findCameraDetailRoiById({
      roiId: selectedRoiId.value,
      ...getAllRoiCollections()
    }))
    if (!selectedExists) {
      const firstRoi = buildCameraDetailRoiList({
        kind: roiType.value,
        showAll: true,
        ...getAllRoiCollections()
      })[0]
      selectedRoiId.value = firstRoi?.id || ''
    }
    return
  }

  if (!selectedRoiId.value || !roiResults.value.some(item => item.roi_id === selectedRoiId.value)) {
    const firstAbnormal = roiResults.value.find(item => item.is_abnormal)
    selectedRoiId.value = firstAbnormal?.roi_id || roiResults.value[0].roi_id || ''
  }
}

function getRoiRuntime(roiId) {
  if (!roiId) {
    return null
  }
  return roiResultsById.value[roiId] || null
}

function scrollToSelectedRoi() {
  if (!selectedRoiId.value) {
    return
  }

  nextTick(() => {
    const selector = `[data-roi-id="${selectedRoiId.value}"]`
    const element = document.querySelector(selector)
    element?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  })
}

function selectRoi(roiId, scrollIntoView = false) {
  if (!roiId) {
    return
  }

  selectedRoiId.value = roiId
  const overlay = overlayRois.value.find(item => item.roi_id === roiId)
  if (overlay?.roi_type) {
    roiType.value = overlay.roi_type
  }
  if (scrollIntoView) {
    scrollToSelectedRoi()
  }
}

function scrollToRoiConfigSection() {
  nextTick(() => {
    const section = document.querySelector('.remediation-banner') || document.querySelector('.roi-toolbar')
    section?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  })
}

function applyWaterAcceptanceRemediationSelection() {
  if (!camera.value) {
    return
  }

  const remediation = waterAcceptanceRemediation.value
  if (!remediation.hasTarget) {
    return
  }

  if (remediation.roiType) {
    roiType.value = remediation.roiType
  }

  const scopedRois = getRoiCollection(remediation.roiType || roiType.value)
  if (remediation.roiId) {
    const hasExactRoi = scopedRois.some(item => item.id === remediation.roiId)
    if (hasExactRoi) {
      selectRoi(remediation.roiId, true)
    }
  } else if (remediation.roiType === 'water_leak' && scopedRois.length && !selectedRoiId.value) {
    selectRoi(scopedRois[0].id, true)
  }

  if (remediation.focus === 'roi') {
    scrollToRoiConfigSection()
  }
}

function clearWaterAcceptanceRemediationCompletionNotice() {
  remediationCompletionCheckRequested.value = false
  remediationCompletionNotice.value = null
}

function requestWaterAcceptanceRemediationCompletionCheck() {
  if (!waterAcceptanceRemediation.value.hasTarget) {
    return
  }
  remediationCompletionCheckRequested.value = true
  remediationCompletionNotice.value = null
}

function evaluateWaterAcceptanceRemediationCompletion() {
  if (!remediationCompletionCheckRequested.value) {
    return
  }

  remediationCompletionCheckRequested.value = false
  const completionState = buildWaterAcceptanceRemediationCompletionState({
    targets: waterAcceptanceRoomEntry.value?.remediation_targets || [],
    currentCameraId: route.params.id,
    currentQuery: waterAcceptanceRemediation.value
  })
  remediationCompletionNotice.value = completionState.resolved ? completionState : null
}

async function loadWaterAcceptanceRoomQueue(room = waterAcceptanceRemediation.value.room) {
  const normalizedRoom = typeof room === 'string' ? room.trim() : ''
  if (!normalizedRoom) {
    return
  }

  try {
    await operationsStore.fetchOverview()
  } catch (error) {
    console.error('Load water acceptance room queue failed:', error)
  }
}

function openWaterAcceptanceRoomScope() {
  const room = waterAcceptanceRemediation.value.room
  if (!room) {
    return
  }
  clearWaterAcceptanceRemediationCompletionNotice()
  router.push(buildWaterAcceptanceRoomRoute({
    room,
    extraQuery: route.query
  }))
}

function openWaterAcceptanceRoomCloseout(waterView) {
  const room = waterAcceptanceRemediation.value.room
  if (!room) {
    return
  }
  clearWaterAcceptanceRemediationCompletionNotice()
  router.push(buildWaterAcceptanceRoomRoute({
    room,
    waterView,
    extraQuery: route.query
  }))
}

function openWaterAcceptanceQueueTarget(target) {
  if (!target?.camera_id) {
    return
  }
  clearWaterAcceptanceRemediationCompletionNotice()
  router.push(buildWaterAcceptanceRemediationRoute(target, route.query))
}

function handleRealtimeEvent(event) {
  const message = event?.detail
  if (!message || message.type !== 'camera_roi_update') {
    return
  }
  if (message.camera_id !== route.params.id) {
    return
  }

  applyRoiResults(message.items || [])
}

function clearLiveTimers() {
  if (snapshotTimer) {
    window.clearInterval(snapshotTimer)
    snapshotTimer = null
  }
  if (runtimeTimer) {
    window.clearInterval(runtimeTimer)
    runtimeTimer = null
  }
}

function syncLiveTimers() {
  clearLiveTimers()
  const plan = buildCameraDetailPollingPlan({
    status: camera.value?.status,
    visible: document.visibilityState === 'visible',
    snapshotUnavailable: liveAvailability.value.snapshotUnavailable,
    statsUnavailable: liveAvailability.value.statsUnavailable,
    drawMode: drawMode.value || Boolean(dragStart.value),
    editingRoi: isRoiEditingActive.value,
    previewActive: Boolean(previewState.value?.preview_active)
  })

  if (!plan.shouldPoll) {
    return
  }

  if (plan.pollSnapshot) {
    snapshotTimer = window.setInterval(() => {
      loadSnapshot({ silent: true }).catch(() => null)
    }, plan.snapshotIntervalMs)
  }

  if (plan.pollStats) {
    runtimeTimer = window.setInterval(() => {
      Promise.all([loadStats({ silent: true }), loadRoiResults({ silent: true })]).catch(() => null)
    }, plan.runtimeIntervalMs)
  }
}

function handleVisibilityChange() {
  roiFreshnessClock.value = performance.now()
  syncLiveTimers()
}

async function loadCamera() {
  camera.value = await cameraApi.get(route.params.id)
  cabinetTemplateBindings.value = JSON.parse(JSON.stringify(camera.value?.config?.cabinet_template_bindings || []))
  indicatorRois.value = (camera.value?.indicators || []).map((item, index) => hydrateIndicatorRoi(item, index))
  meterRois.value = (camera.value?.meters || []).map((item, index) => hydrateMeterRoi(item, index))
  switchRois.value = (camera.value?.switches || []).map((item, index) => hydrateSwitchRoi(item, index))
  waterLeakRois.value = (camera.value?.rois || [])
    .filter(item => item?.type === 'water_leak')
    .map((item, index) => hydrateWaterLeakRoi(item, index))
  syncSceneForm(camera.value?.config)
  syncReliabilityConfig(camera.value?.config)
}

async function performLoadStats(options = {}) {
  try {
    stats.value = await cameraApi.getStats(route.params.id, { skipErrorLog: Boolean(options.silent) })
    liveAvailability.value.statsUnavailable = false
  } catch (error) {
    stats.value = null
    if (isCameraDetailNotFoundError(error)) {
      liveAvailability.value.statsUnavailable = true
      syncLiveTimers()
      return
    }
    throw error
  }
}

async function performLoadRoiResults(options = {}) {
  const requestedCameraId = String(route.params.id)
  const requestedAt = performance.now()
  try {
    const response = await cameraApi.getRoiResults(requestedCameraId, { skipErrorLog: Boolean(options.silent) })
    if (requestedCameraId !== String(route.params.id)) return
    applyRoiResults(response?.items || [], Math.max(0, (performance.now() - requestedAt) / 1000))
  } catch (error) {
    if (requestedCameraId !== String(route.params.id)) return
    if (isCameraDetailNotFoundError(error)) {
      applyRoiResults([])
      return
    }
    throw error
  }
}

async function performLoadPreviewState(options = {}) {
  try {
    const response = await cameraApi.getRoiPreview(route.params.id, { skipErrorLog: Boolean(options.silent) })
    previewState.value = response?.preview || null
  } catch (error) {
    previewState.value = null
    if (isCameraDetailNotFoundError(error)) {
      return
    }
    throw error
  }
}

async function performLoadSnapshot(options = {}) {
  try {
    const snapshot = await cameraApi.getSnapshot(route.params.id, { skipErrorLog: Boolean(options.silent) })
    if (snapshot?.available === false) {
      snapshotSrc.value = ''
      liveAvailability.value.snapshotUnavailable = true
      syncLiveTimers()
      return
    }
    snapshotSrc.value = snapshot?.image ? `data:image/jpeg;base64,${snapshot.image}` : ''
    liveAvailability.value.snapshotUnavailable = false
  } catch (error) {
    snapshotSrc.value = ''
    if (isCameraDetailNotFoundError(error)) {
      liveAvailability.value.snapshotUnavailable = true
      syncLiveTimers()
      return
    }
    throw error
  }
}

const loadStats = createSingleFlightRunner(performLoadStats)
const loadRoiResults = createSingleFlightRunner(performLoadRoiResults)
const loadPreviewState = createSingleFlightRunner(performLoadPreviewState)
const loadSnapshot = createSingleFlightRunner(performLoadSnapshot)

async function performRefreshDetail() {
  try {
    resetLiveAvailability()
    await loadCamera()
    await Promise.all([
      loadWaterAcceptanceRoomQueue(),
      loadRoiResults({ silent: true }),
      loadPreviewState({ silent: true })
    ])

    if (shouldFetchCameraRuntime(camera.value?.status)) {
      await Promise.all([
        loadStats({ silent: true }),
        loadSnapshot({ silent: true })
      ])
    } else {
      stats.value = null
      snapshotSrc.value = ''
    }

    evaluateWaterAcceptanceRemediationCompletion()
    applyWaterAcceptanceRemediationSelection()
    syncLiveTimers()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '摄像头详情加载失败。')
  }
}

const refreshDetail = createSingleFlightRunner(performRefreshDetail)

async function saveReliabilityConfig() {
  try {
    const parsedProfile = JSON.parse(fireSmokeProfileText.value || '{}')
    if (!parsedProfile || Array.isArray(parsedProfile) || typeof parsedProfile !== 'object') {
      throw new Error('Fire/smoke day-night thresholds must be a JSON object')
    }
    const payload = {
      ...reliabilityConfig.value,
      fire_smoke_day_night_profiles: parsedProfile
    }
    await cameraApi.update(route.params.id, { config: payload })
    ElMessage.success('可靠性配置已保存。')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '可靠性配置保存失败。')
  }
}

async function saveSceneTemplate() {
  try {
    await cameraApi.update(route.params.id, {
      config: buildSceneConfigPatch(sceneForm.value)
    })
    ElMessage.success('场景模板已保存。')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '场景模板保存失败。')
  }
}

async function saveRois(options = {}) {
  if (roiSaving.value) return false
  const cameraId = String(route.params.id)
  const payload = buildRoiPayloadDraft()
  const bindingBaseline = JSON.stringify(camera.value?.config?.cabinet_template_bindings || [])
  const bindings = pruneCabinetTemplateBindings(JSON.parse(JSON.stringify(cabinetTemplateBindings.value)), {
    indicator: payload.indicators, meter: payload.meters, switch: payload.switches, water_leak: payload.water_leak_rois
  })
  const validation = validateCameraDetailRoiPayloads(payload)
  if (!validation.ok) {
    ElMessage.error(validation.message)
    return false
  }

  roiSaving.value = true
  try {
    const operations = [
      { key: 'indicators', request: () => cameraApi.updateIndicators(cameraId, payload.indicators) },
      { key: 'meters', request: () => cameraApi.updateMeters(cameraId, payload.meters) },
      { key: 'switches', request: () => cameraApi.updateSwitches(cameraId, payload.switches) },
      { key: 'water_leak_rois', request: () => cameraApi.updateWaterLeakRois(cameraId, payload.water_leak_rois) }
    ]
    // Every endpoint reads and writes the same camera row. Keep each write
    // sequential, and preserve per-section failure reporting for partial saves.
    const settled = []
    for (const operation of operations) {
      try { settled.push({ status: 'fulfilled', value: await operation.request() }) }
      catch (reason) { settled.push({ status: 'rejected', reason }) }
    }
    const summary = summarizeRoiSaveResults(
      operations.map((item, index) => ({
        key: item.key,
        ...settled[index]
      }))
    )

    if (!summary.ok) {
      verificationRefreshKey.value++
      ElMessage.error(summary.message)
      return false
    }

    if (JSON.stringify(bindings) !== bindingBaseline) {
      try {
        await cameraApi.update(cameraId, { config: { cabinet_template_bindings: bindings } })
      } catch (error) {
        verificationRefreshKey.value++
        ElMessage.error(`ROI 已保存，但模板来源未保存，请重试保存 ROI。${error.response?.data?.detail || ''}`)
        return false
      }
    }

    if (cameraId !== String(route.params.id)) return true
    requestWaterAcceptanceRemediationCompletionCheck()
    await recordCopilotWorkflowAction('save_roi_config', {
      result: {
        roi_count: totalRoiCount.value
      }
    })
    copilotImportedDraftIds.value = []
    ElMessage.success(options.successMessage || summary.message)
    await refreshDetail()
    return true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'ROI 配置保存失败。')
    return false
  } finally {
    roiSaving.value = false
  }
}

async function captureWaterLeakBaseline() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'water_leak') {
    return false
  }
  if (!isPersistedWaterLeakRoi(roi)) {
    ElMessage.error('请先保存该积水 ROI，再采集干燥基线。')
    return
  }
  if (camera.value?.status !== 'analyzing') {
    ElMessage.error('摄像头开始分析后才能采集干燥基线。')
    return
  }
  try {
    await cameraApi.captureWaterLeakBaseline(route.params.id, roi.id)
    await recordCopilotWorkflowAction('capture_dry_baseline', {
      result: {
        roi_id: roi.id
      }
    })
    requestWaterAcceptanceRemediationCompletionCheck()
    ElMessage.success('积水干燥基线已采集。')
    await refreshDetail()
    await loadRoiResults({ silent: true })
    return true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '积水干燥基线采集失败。')
  }
}

async function clearWaterLeakBaseline() {
  const roi = selectedRoiDraft.value
  if (!roi || selectedRoiKind.value !== 'water_leak' || !roi.baseline_captured_at) {
    return
  }
  if (!isPersistedWaterLeakRoi(roi)) {
    ElMessage.error('请先保存该积水 ROI，再清除干燥基线。')
    return
  }

  try {
    await cameraApi.clearWaterLeakBaseline(route.params.id, roi.id)
    ElMessage.success('积水干燥基线已清除。')
    await refreshDetail()
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '积水干燥基线清除失败。')
  }
}

async function startPreview() {
  const payload = buildRoiPayloadDraft()
  const validation = validateCameraDetailRoiPayloads(payload)
  if (!validation.ok) {
    ElMessage.error(validation.message)
    return false
  }

  try {
    previewState.value = await cameraApi.startRoiPreview(route.params.id, {
      ...payload,
      duration_seconds: previewDuration.value
    })
    ElMessage.success('ROI 预览已启动。')
    await loadRoiResults({ silent: true })
    return true
  } catch (error) {
    const detail = String(error.response?.data?.detail || error.message || '').trim()
    ElMessage.error(detail ? `ROI 预览启动失败：${detail}` : 'ROI 预览启动失败。')
    return false
  }
}

async function clearPreview() {
  try {
    await cameraApi.clearRoiPreview(route.params.id)
    previewState.value = null
    ElMessage.success('ROI 预览已停止。')
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'ROI 预览停止失败。')
  }
}

function getCaptureFilenamePrefix() {
  return `${route.params.id || camera.value?.name || '摄像头'}-火灾烟雾`
}

function getPreferredAnnotationProject() {
  return annotationProjects.value.find(project => {
    const labels = project.labels || []
    return labels.includes('fire') && labels.includes('smoke')
  }) || annotationProjects.value[0] || null
}

function formatCaptureProjectLabels(labels = []) {
  return (Array.isArray(labels) ? labels : [])
    .map(label => getVisualLabelText(label))
    .filter(Boolean)
    .join('、')
}

async function openCaptureSampleDialog() {
  try {
    await annotationStore.fetchProjects()
    const selectedProject = annotationProjects.value.find(project => project.id === captureForm.value.projectId)
      || getPreferredAnnotationProject()
    captureForm.value = {
      projectId: selectedProject?.id || '',
      filenamePrefix: getCaptureFilenamePrefix()
    }
    captureDialogVisible.value = true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '标注项目加载失败。')
  }
}

async function createCaptureProject() {
  captureProjectSubmitting.value = true
  try {
    const project = await annotationStore.createProject(buildDefaultFireSmokeProjectDraft())
    captureForm.value.projectId = project.id
    ElMessage.success('标注项目已创建。')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '标注项目创建失败。')
  } finally {
    captureProjectSubmitting.value = false
  }
}

async function submitAnnotationSample() {
  captureSubmitting.value = true
  try {
    const item = await cameraApi.captureAnnotationSample(
      route.params.id,
      buildCaptureSamplePayload({
        projectId: captureForm.value.projectId,
        cameraId: route.params.id,
        filenamePrefix: captureForm.value.filenamePrefix
      })
    )
    ElMessage.success(`样本已加入队列：${item.filename || item.id}`)
    captureDialogVisible.value = false
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '样本加入队列失败。')
  } finally {
    captureSubmitting.value = false
  }
}

function openAnnotationWorkspace(projectId = '') {
  const query = projectId ? { project_id: projectId } : {}
  router.push({ name: 'AnnotationWorkspace', query })
}

async function openCopyDialog() {
  try {
    const cameras = await cameraApi.getAll()
    copyCandidates.value = (cameras || []).filter(item => item.id !== route.params.id)
    copyTargetIds.value = []
    copyMode.value = 'alarm_rules'
    copyReplaceExisting.value = false
    copyResultSummary.value = null
    copyManualMappingRows.value = []
    copyDialogVisible.value = true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '复制目标加载失败。')
  }
}

function selectCopyTargetGroup(groupKey) {
  const group = copyTargetGroups.value[groupKey]
  copyTargetIds.value = group ? [...group.ids] : []
  clearCopyState()
}

function clearCopyResult() {
  copyResultSummary.value = null
}

function clearCopyState() {
  copyResultSummary.value = null
  copyManualMappingRows.value = []
}

function clearCopyTargets() {
  copyTargetIds.value = []
  clearCopyState()
}

function getCopyMappingOptions(row) {
  return copyTargetRoiOptions.value?.[row.camera_id]?.[row.roi_type] || []
}

function getCopyRoiMappings() {
  return serializeRoiAlarmRuleCopyMappings(copyManualMappingRows.value)
}

function syncCopyManualMappingRows(response) {
  const selectedTargetIds = new Set(copyTargetIds.value)
  const previousRows = copyManualMappingRows.value
  const previousByKey = new Map(previousRows.map(row => [row.key, row]))
  const mergedByKey = new Map(
    previousRows
      .filter(row => selectedTargetIds.has(row.camera_id) && row.target_roi_id)
      .map(row => [row.key, { ...row }])
  )

  for (const row of buildRoiAlarmRuleCopyManualMappingRows(response)) {
    const previous = previousByKey.get(row.key)
    mergedByKey.set(row.key, {
      ...row,
      target_roi_id: previous?.target_roi_id || row.target_roi_id || ''
    })
  }

  copyManualMappingRows.value = Array.from(mergedByKey.values())
}

function getCopyResultTagType(status) {
  if (['success', 'Updated'].includes(status)) {
    return 'success'
  }
  if (['partial', 'preview_partial', 'No changes'].includes(status)) {
    return 'warning'
  }
  if (['failed', 'Not found'].includes(status)) {
    return 'danger'
  }
  return 'info'
}

function getCopyResultStatusText(status) {
  const map = {
    success: '完成',
    partial: '部分完成',
    preview: '预览',
    preview_partial: '预览',
    preview_no_changes: '预览',
    no_changes: '无变化',
    failed: '失败'
  }
  return map[status] || status || '结果'
}

async function previewCopyImpact() {
  if (copyTargetIds.value.length === 0) {
    ElMessage.warning('至少选择一台目标摄像头。')
    return
  }
  copyPreviewSubmitting.value = true
  try {
    const response = await cameraApi.previewRoiAlarmRuleCopy(route.params.id, copyTargetIds.value, {
      replaceExisting: copyReplaceExisting.value,
      roiMappings: getCopyRoiMappings()
    })
    copyResultSummary.value = buildRoiAlarmRuleCopyResultSummary(response)
    syncCopyManualMappingRows(response)
    ElMessage.success(copyResultSummary.value.message)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'ROI 报警规则复制预览失败。')
  } finally {
    copyPreviewSubmitting.value = false
  }
}

async function submitCopy() {
  if (copyTargetIds.value.length === 0) {
    ElMessage.warning('至少选择一台目标摄像头。')
    return
  }
  copySubmitting.value = true
  try {
    if (copyMode.value === 'alarm_rules') {
      const response = await cameraApi.copyRoiAlarmRules(route.params.id, copyTargetIds.value, {
        replaceExisting: copyReplaceExisting.value,
        roiMappings: getCopyRoiMappings()
      })
      copyResultSummary.value = buildRoiAlarmRuleCopyResultSummary(response)
      syncCopyManualMappingRows(response)
      ElMessage.success(copyResultSummary.value.message)
    } else {
      const response = await cameraApi.copyRoiProfile(route.params.id, copyTargetIds.value)
      ElMessage.success(`已复制到 ${response.copied} 台摄像头，请在目标机位重新逐点标定并采集积水基线。`)
      copyResultSummary.value = null
      copyDialogVisible.value = false
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'ROI 配置复制失败。')
  } finally {
    copySubmitting.value = false
  }
}

async function startAnalysis() {
  try {
    await cameraApi.startAnalysis(route.params.id)
    ElMessage.success('分析已启动。')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '分析启动失败。')
  }
}

async function stopAnalysis() {
  try {
    await cameraApi.stopAnalysis(route.params.id)
    ElMessage.success('分析已停止。')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '分析停止失败。')
  }
}

function getCameraTypeText(type) {
  const map = {
    hikvision: 'Hikvision',
    ezviz: 'EZVIZ',
    dahua: 'Dahua',
    uniview: 'Uniview'
  }
  return map[type] || type || '-'
}

function getStatusTag(status) {
  const map = { online: 'success', offline: 'info', analyzing: 'warning', error: 'danger' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { online: '在线', offline: '离线', analyzing: '分析中', error: '异常' }
  return map[status] || status || '-'
}

function getRoiTypeText(type) {
  const map = { indicator: '指示灯', meter: '仪表', switch: '开关', water_leak: '积水' }
  return map[type] || type || '-'
}

function getTemplatePreviewStatusType(status) {
  const map = { ready: 'success', needs_calibration: 'warning', blocked: 'danger' }
  return map[status] || 'info'
}

function getTemplatePreviewStatusText(status) {
  const map = {
    ready: '可应用',
    needs_calibration: '需校准',
    blocked: '已阻止'
  }
  return map[status] || status || '-'
}

function getTemplatePreviewMessageType(type) {
  const map = { error: 'danger', warning: 'warning', info: 'info' }
  return map[type] || 'info'
}

function getTemplateCalibrationStatusType(status) {
  const map = {
    passed: 'success',
    checking: 'warning',
    needs_attention: 'warning',
    blocked: 'danger'
  }
  return map[status] || 'info'
}

function getTemplateCalibrationStatusText(status) {
  const map = {
    passed: '预览正常（待逐点核对）',
    checking: '检查中',
    needs_attention: '需复核',
    blocked: '配置阻止'
  }
  return map[status] || status || '-'
}

function getTemplateCalibrationRowType(status, severity = '') {
  if (status === 'passed') {
    return 'success'
  }
  if (status === 'config_issue' || severity === 'critical' || severity === 'error') {
    return 'danger'
  }
  if (status === 'quality_issue' || status === 'rule_hit') {
    return 'warning'
  }
  return 'info'
}

function getAlarmRuleCoverageStatusType(status) {
  const map = {
    ready: 'success',
    needs_rules: 'warning',
    needs_fix: 'danger',
    empty: 'info'
  }
  return map[status] || 'info'
}

function getAlarmRuleCoverageStatusText(status) {
  const map = {
    ready: '规则就绪',
    needs_rules: '需要规则',
    needs_fix: '需要修正规则',
    empty: '无控制柜 ROI'
  }
  return map[status] || status || '-'
}

function getAlarmRuleCoverageRowType(status) {
  const map = {
    covered: 'success',
    missing: 'warning',
    invalid: 'danger'
  }
  return map[status] || 'info'
}

function formatTemplatePreviewImage(image = {}) {
  const width = Math.round(Number(image.width || 0))
  const height = Math.round(Number(image.height || 0))
  return width > 0 && height > 0 ? `${width}x${height}` : '-'
}

function formatTemplatePreviewScale(scale = {}) {
  const x = Number(scale.x || 1).toFixed(2)
  const y = Number(scale.y || 1).toFixed(2)
  return `${x}x / ${y}x`
}

function getRoiWizardStatusText(status) {
  const map = {
    finish: '完成',
    process: '当前',
    wait: '等待',
    error: '检查'
  }
  return map[status] || status || '-'
}

function getWaterAcceptanceRemediationIssueText(issueCode) {
  const map = {
    baseline_file_missing: '基线文件缺失',
    baseline_missing: '未采集基线',
    no_roi: '未配置积水 ROI'
  }
  return map[issueCode] || issueCode || '整改'
}

function getQualityText(item) {
  if (item?.state === 'stale') return '结果已失效'
  if (item?.quality_ok === undefined) {
    return '-'
  }

  const map = {
    normal: '正常',
    too_dark: '过暗',
    too_bright: '过亮',
    blurry: '模糊',
    invalid_roi: 'ROI 无效'
  }
  return map[item.quality_status] || item.quality_status || '-'
}

function formatConfirmation(item) {
  if (item?.state === 'stale') return '结果已失效'
  if (item?.required_confirmation_count === undefined) {
    return item?.confirmed ? '已确认' : '-'
  }
  return `${item.confirmation_count || 0}/${item.required_confirmation_count}${item.confirmed ? ' 已确认' : ' 待确认'}`
}

function formatDurationConfirmation(item) {
  if (item?.state === 'stale') return '结果已失效'
  const required = Number(item?.required_duration_seconds)
  if (!Number.isFinite(required) || required <= 0) {
    return '-'
  }
  if (item?.duration_confirmed) {
    return `已完成 (${required.toFixed(1)} 秒)`
  }
  const elapsed = Math.max(0, Number(item?.abnormal_duration_seconds || 0))
  return `${Math.min(elapsed, required).toFixed(1)}/${required.toFixed(1)} 秒`
}

function formatQualityScore(item) {
  const score = Number(item?.quality_score)
  if (!Number.isFinite(score)) {
    return '-'
  }
  const count = Number(item?.quality_issue_count || 0)
  const required = Number(item?.required_quality_issue_count || 0)
  const calibration = item?.calibration_recommended
    ? '，建议重新标定'
    : count > 0 && required > 0
      ? `，质量异常 ${count}/${required} 帧`
      : ''
  return `${Math.max(0, Math.min(1, score)).toFixed(2)}${calibration}`
}

function formatState(item) {
  if (item?.state_label) {
    return item.state_label
  }

  if (!item?.state) {
    return '-'
  }

  const map = {
    normal: '正常',
    on: '亮',
    off: '灭',
    high: '高',
    low: '低',
    unavailable: '不可用'
  }
  return map[item.state] || item.state
}

function formatUptime(seconds) {
  if (seconds === null || seconds === undefined) {
    return '-'
  }

  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${hours}小时${minutes}分钟`
}

function formatTime(value) {
  if (!value) {
    return '-'
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return String(value)
  }
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false
  })
}

function formatInterval(value) {
  if (value === null || value === undefined) {
    return '-'
  }
  return `${Number(value).toFixed(2)} s`
}

watch(selectedCustomCabinetTemplate, template => {
  if (!template) return
  cabinetIdentity.value = normalizeCabinetIdentity(template.cabinet_identity)
  customCabinetTemplateName.value = template.name || ''
})

watch(() => camera.value?.status, () => {
  syncLiveTimers()
})

watch(
  () => [selectedRoiId.value, selectedRoiKind.value, selectedRoiDraft.value?.meter_type, selectedRoiDraft.value?.switch_type],
  () => {
    syncSelectedRoiFieldCalibrationDraft()
  },
  { immediate: true }
)

watch(
  () => [selectedRoiId.value, selectedRoiKind.value, selectedRoiDraft.value?.meter_type, selectedRoiDraft.value?.pointer_backend],
  () => {
    const roi = selectedRoiDraft.value
    if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type === 'digital') {
      return
    }
    if (roi.pointer_backend === 'panel_pointer') {
      selectedMeterPointerArchetype.value = roi.panel_detection_profile === 'upper_vertical'
        ? 'square_panel_voltage'
        : 'square_panel_current'
      return
    }
    selectedMeterPointerArchetype.value = 'round_pressure'
  }
)

watch(
  () => ({
    drawMode: drawMode.value,
    selectedRoiId: selectedRoiId.value,
    previewActive: Boolean(previewState.value?.preview_active)
  }),
  () => {
    syncLiveTimers()
  }
)

watch(
  () => route.params.id,
  async (cameraId, previousCameraId) => {
    if (!cameraId || cameraId === previousCameraId) {
      return
    }
    await refreshDetail()
  }
)

watch(
  () => ({
    room: waterAcceptanceRemediation.value.room,
    roiId: waterAcceptanceRemediation.value.roiId,
    roiType: waterAcceptanceRemediation.value.roiType,
    issueCode: waterAcceptanceRemediation.value.issueCode,
    focus: waterAcceptanceRemediation.value.focus
  }),
  (current) => {
    loadWaterAcceptanceRoomQueue(current.room).catch(() => null)
    applyWaterAcceptanceRemediationSelection()
  }
)

watch(
  () => route.query.copilotWorkflowId,
  async (workflowId, previousWorkflowId) => {
    if (!workflowId || workflowId === previousWorkflowId) {
      return
    }
    await openCopilotWorkflowFromRoute()
  }
)

watch(
  () => [selectedRoiId.value, selectedRoiKind.value, selectedRoiDraft.value?.meter_type],
  () => {
    const roi = selectedRoiDraft.value
    if (!roi || selectedRoiKind.value !== 'meter' || roi.meter_type !== 'digital') {
      digitalDisplayCropDrawMode.value = false
      digitalDisplayCropDrag.value = null
    }
  }
)

onMounted(async () => {
  roiFreshnessTimer = window.setInterval(() => { roiFreshnessClock.value = performance.now() }, 1000)
  window.addEventListener(MONITOR_REALTIME_EVENT, handleRealtimeEvent)
  document.addEventListener('visibilitychange', handleVisibilityChange)
  await refreshDetail()
  await openCopilotWorkflowFromRoute()
})

onUnmounted(() => {
  window.clearInterval(roiFreshnessTimer)
  clearLiveTimers()
  window.removeEventListener(MONITOR_REALTIME_EVENT, handleRealtimeEvent)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<style scoped lang="scss">
.cabinet-identity-panel { padding: 16px; margin: 12px 0; border: 1px solid var(--el-border-color); border-radius: 8px; }
.cabinet-identity-panel > .el-input { margin-top: 10px; }
.cabinet-identity-panel__fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; margin-top: 10px; }
.cabinet-identity-panel p { color: var(--el-text-color-secondary); font-size: 13px; }
.header-main,
.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.snapshot-box {
  min-height: 360px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #0f172a;
  border-radius: 10px;
  overflow: hidden;
}

.snapshot-stage {
  position: relative;
  width: 100%;
}

.snapshot-box img {
  width: 100%;
  height: auto;
  object-fit: contain;
  display: block;
}

.roi-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.roi-rect {
  position: absolute;
  border: 2px solid #38bdf8;
  background: rgba(56, 189, 248, 0.12);
  box-sizing: border-box;
  pointer-events: auto;
  cursor: pointer;
  transition: box-shadow 0.2s ease, transform 0.2s ease;
}

.roi-rect:hover {
  transform: scale(1.01);
}

.roi-rect--selected {
  border-width: 3px;
}

.roi-rect--draft {
  border-style: dashed;
  pointer-events: none;
}

.roi-rect--digital-display {
  border-style: dashed;
  border-width: 2px;
  pointer-events: auto;
  cursor: move;
}

.roi-rect__label {
  position: absolute;
  top: -24px;
  left: 0;
  padding: 2px 6px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.88);
  color: #fff;
  font-size: 11px;
  white-space: nowrap;
}

.runtime-sections {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.roi-inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.roi-inline-hint {
  color: #64748b;
  font-size: 12px;
}

.roi-resize-handle {
  position: absolute;
  width: 12px;
  height: 12px;
  padding: 0;
  border: 2px solid #fff;
  border-radius: 999px;
  background: #f59e0b;
  box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.3);
  cursor: nwse-resize;
}

.roi-resize-handle--ne,
.roi-resize-handle--sw {
  cursor: nesw-resize;
}

.roi-resize-handle--n,
.roi-resize-handle--s {
  cursor: ns-resize;
}

.roi-resize-handle--w,
.roi-resize-handle--e {
  cursor: ew-resize;
}

.runtime-summary-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.runtime-summary-strip__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 42px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
  color: #475569;
  font-size: 12px;
}

.runtime-summary-strip__item strong {
  color: #0f172a;
  font-size: 16px;
}

.runtime-section__title {
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 600;
  color: #475569;
}

.runtime-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.runtime-item {
  padding: 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  cursor: pointer;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, background 0.2s ease;
}

.runtime-item--active {
  border-color: #0f172a;
  box-shadow: 0 12px 24px rgba(15, 23, 42, 0.08);
  background: #ffffff;
}

.runtime-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.runtime-name,
.roi-name {
  font-weight: 600;
  color: #0f172a;
}

.runtime-meta,
.roi-coord,
.runtime-diagnostic {
  font-size: 12px;
  color: #64748b;
}

.runtime-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;
  margin-top: 10px;
  font-size: 13px;
  color: #334155;
}

.runtime-diagnostic {
  margin-top: 8px;
}

.runtime-rule {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  font-size: 12px;
  color: #334155;
  flex-wrap: wrap;
}

.scene-form :deep(.el-select),
.scene-form :deep(.el-input),
.roi-editor :deep(.el-select),
.roi-editor :deep(.el-input),
.roi-editor :deep(.el-input-number) {
  width: 100%;
}

.roi-preset-toolbar,
.switch-state-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.meter-pointer-guide {
  width: 100%;
  padding: 12px;
  border: 1px solid #bae6fd;
  border-radius: 10px;
  background: linear-gradient(135deg, #f0f9ff 0%, #ecfeff 100%);
  color: #0f172a;
}

.meter-pointer-guide__head {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 8px;
}

.meter-pointer-guide__head strong {
  color: #075985;
}

.meter-pointer-guide__head span,
.meter-pointer-guide__grid {
  color: #475569;
  font-size: 12px;
  line-height: 1.6;
}

.meter-pointer-guide__actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 10px;
}

.scale-preview {
  margin-top: 10px;
  display: flex;
  justify-content: center;
}

.scale-preview svg {
  width: 160px;
  height: 160px;
  overflow: visible;
}

.scale-preview__dial {
  fill: #f8fafc;
  stroke: #bae6fd;
  stroke-width: 1.2;
}

.scale-preview__needle {
  stroke-width: 1.6;
  stroke-linecap: round;
}

.scale-preview__needle--start {
  stroke: #2563eb;
}

.scale-preview__needle--end {
  stroke: #dc2626;
}

.scale-preview__point {
  fill: #64748b;
}

.scale-preview__point--major {
  fill: #0f172a;
}

.switch-state-list {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.switch-state-row {
  display: grid;
  grid-template-columns: minmax(80px, 1fr) minmax(100px, 1fr) minmax(110px, 140px) auto;
  gap: 8px;
  align-items: center;
}

.roi-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.roi-toolbar__toggles {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.cabinet-template-toolbar,
.custom-template-toolbar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex: 1 1 100%;
  flex-wrap: wrap;
}

.custom-template-toolbar :deep(.el-input) {
  flex: 1 1 180px;
  max-width: 260px;
}

.custom-template-toolbar :deep(.el-select) {
  flex: 1 1 180px;
  max-width: 260px;
}

.custom-template-toolbar :deep(.el-select:first-child) {
  max-width: 300px;
}

.custom-template-transfer__textarea :deep(.el-textarea__inner) {
  font-family: Consolas, 'Courier New', monospace;
}

.copilot-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.copilot-preview-advice {
  margin: 12px 0;
}

.copilot-panel__hint {
  padding: 10px 12px;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  background: #eff6ff;
  color: #1e3a8a;
  font-size: 13px;
  line-height: 1.6;
}

.copilot-panel__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.copilot-panel__templates {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.copilot-panel__template-list {
  display: flex;
  flex: 1;
  gap: 8px;
  flex-wrap: wrap;
}

.copilot-panel__template-list :deep(.el-button) {
  margin-left: 0;
  max-width: 100%;
  white-space: normal;
}

.copilot-report {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 14px;
  border-top: 1px solid #e2e8f0;
}

.copilot-report--prepared {
  border-top-color: #bbf7d0;
}

.copilot-workflow-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.copilot-report__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.copilot-report__title,
.copilot-report__section-title {
  color: #0f172a;
  font-size: 14px;
  font-weight: 700;
}

.copilot-report__meta {
  margin-top: 4px;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
}

.copilot-report__stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.copilot-report__stats > div {
  min-height: 54px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.copilot-report__stats span,
.copilot-report__row span {
  display: block;
  color: #64748b;
  font-size: 12px;
}

.copilot-report__stats strong {
  display: block;
  margin-top: 4px;
  color: #0f172a;
  font-size: 16px;
}

.copilot-report__impact-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-top: 8px;
}

.copilot-report__impact-item {
  min-height: 48px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
}

.copilot-report__impact-item span {
  display: block;
  color: #64748b;
  font-size: 12px;
}

.copilot-report__impact-item strong {
  display: block;
  margin-top: 4px;
  color: #0f172a;
  font-size: 15px;
}

.copilot-report__list {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.copilot-report__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
}

.copilot-report__row strong {
  display: block;
  color: #0f172a;
  font-size: 13px;
}

.copilot-report__row-message {
  margin-top: 4px;
  color: #334155;
  font-size: 12px;
  line-height: 1.5;
}

.copilot-report__badges {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 6px;
}

.template-apply-preview {
  display: flex;
  flex-direction: column;
  gap: 14px;
  max-height: calc(100dvh - 210px);
  overflow-y: auto;
  overflow-x: hidden;
  min-width: 0;
}

.template-apply-preview__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.template-apply-preview__name {
  font-size: 16px;
  font-weight: 700;
  color: #0f172a;
}

.template-apply-preview__meta {
  margin-top: 4px;
  color: #64748b;
  font-size: 12px;
}

.template-apply-preview__stats {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 8px;
}

.template-apply-preview__stats > div {
  min-height: 54px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.template-apply-preview__stats span,
.template-apply-preview__item span,
.template-apply-preview__step-detail {
  display: block;
  color: #64748b;
  font-size: 12px;
}

.template-apply-preview__stats strong {
  display: block;
  margin-top: 4px;
  color: #0f172a;
  font-size: 15px;
}

.template-apply-preview__messages {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.template-apply-preview__messages :deep(.el-tag) {
  max-width: 100%;
  height: auto;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.6;
}

.template-apply-preview__steps {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.template-apply-preview__step {
  display: flex;
  gap: 8px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.template-apply-preview__dot {
  width: 9px;
  height: 9px;
  margin-top: 5px;
  border-radius: 50%;
  background: #94a3b8;
  flex: 0 0 auto;
}

.template-apply-preview__step--process .template-apply-preview__dot {
  background: #d97706;
}

.template-apply-preview__step--error .template-apply-preview__dot {
  background: #dc2626;
}

.template-apply-preview__step-title {
  color: #0f172a;
  font-weight: 600;
  font-size: 13px;
}

.template-apply-preview__items {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  max-height: 220px;
  overflow: auto;
}

.template-apply-preview__item {
  min-height: 58px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.template-apply-preview__item strong {
  display: block;
  margin: 2px 0;
  color: #0f172a;
  font-size: 13px;
}

.template-calibration-panel {
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid #bae6fd;
  border-radius: 8px;
  background: #f0f9ff;
}

.template-calibration-panel__head,
.template-calibration-panel__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.template-calibration-panel__title {
  color: #0f172a;
  font-size: 14px;
  font-weight: 700;
}

.template-calibration-panel__meta {
  margin-top: 2px;
  color: #64748b;
  font-size: 12px;
}

.template-calibration-panel__stats {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  margin-top: 10px;
}

.template-calibration-panel__stats > div {
  padding: 8px 10px;
  border: 1px solid #e0f2fe;
  border-radius: 8px;
  background: #ffffff;
}

.template-calibration-panel__stats span {
  display: block;
  color: #64748b;
  font-size: 12px;
}

.template-calibration-panel__stats strong {
  display: block;
  margin-top: 2px;
  color: #0f172a;
  font-size: 16px;
}

.template-calibration-panel__actions {
  justify-content: space-between;
  margin-top: 10px;
}

.template-calibration-panel__save-state {
  flex: 1 1 260px;
  min-width: 0;
  color: #475569;
  font-size: 12px;
  line-height: 1.5;
}

.template-calibration-panel__save-state--blocked {
  color: #b91c1c;
}

.template-calibration-panel__save-state--checking,
.template-calibration-panel__save-state--needs_attention {
  color: #92400e;
}

.template-calibration-panel__save-state--passed {
  color: #166534;
}

.template-calibration-panel__buttons {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.template-calibration-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 10px;
}

.template-calibration-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px 10px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
  cursor: pointer;
}

.template-calibration-row--quality_issue,
.template-calibration-row--rule_hit {
  border-color: #fde68a;
  background: #fffbeb;
}

.template-calibration-row--config_issue {
  border-color: #fecaca;
  background: #fff7ed;
}

.template-calibration-row__name {
  color: #0f172a;
  font-size: 13px;
  font-weight: 600;
}

.template-calibration-row__meta,
.template-calibration-row__detail {
  color: #64748b;
  font-size: 12px;
}

.template-calibration-row__detail {
  grid-column: 1 / -1;
}

.remediation-banner {
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fff7ed;
}

.remediation-banner__title {
  font-size: 13px;
  font-weight: 600;
  color: #9a3412;
}

.remediation-banner__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #9f1239;
}

.remediation-completion {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #bbf7d0;
  border-radius: 8px;
  background: #f0fdf4;
  flex-wrap: wrap;
}

.remediation-completion__title {
  font-size: 13px;
  font-weight: 600;
  color: #15803d;
}

.remediation-completion__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #475569;
}

.remediation-completion__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.remediation-queue {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  background: #eff6ff;
  flex-wrap: wrap;
}

.remediation-queue__title {
  font-size: 13px;
  font-weight: 600;
  color: #1d4ed8;
}

.remediation-queue__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #475569;
}

.remediation-queue__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.roi-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}

.roi-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  cursor: pointer;
}

.roi-item--active {
  border-color: #0f172a;
  background: #ffffff;
}

.roi-item__actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.roi-kind {
  font-size: 12px;
  color: #475569;
}

.roi-empty {
  font-size: 12px;
  color: #94a3b8;
}

.roi-editor {
  margin-bottom: 12px;
  padding: 12px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.roi-editor__title {
  margin-bottom: 12px;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.roi-wizard-steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}

.roi-wizard-step {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
}

.roi-wizard-step__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #cbd5e1;
  flex: 0 0 auto;
}

.roi-wizard-step__title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
}

.roi-wizard-step__status {
  margin-left: auto;
  color: #64748b;
  font-size: 11px;
  flex: 0 0 auto;
}

.roi-wizard-step--finish {
  border-color: #bae6fd;
  background: #f0f9ff;
}

.roi-wizard-step--finish .roi-wizard-step__dot {
  background: #0284c7;
}

.roi-wizard-step--process {
  border-color: #fde68a;
  background: #fffbeb;
}

.roi-wizard-step--process .roi-wizard-step__dot {
  background: #d97706;
}

.roi-wizard-step--error {
  border-color: #fed7aa;
  background: #fff7ed;
  color: #9a3412;
}

.roi-wizard-step--error .roi-wizard-step__dot {
  background: #ea580c;
}

.roi-calibration-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
}

.roi-calibration-summary__main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 12px;
  color: #334155;
  flex-wrap: wrap;
}

.field-calibration-panel {
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #f8fafc;
}

.field-calibration-panel__head,
.field-calibration-panel__inline {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.field-calibration-panel__head {
  justify-content: space-between;
  margin-bottom: 10px;
}

.field-calibration-panel__title {
  color: #0f172a;
  font-size: 14px;
  font-weight: 700;
}

.field-calibration-panel__meta {
  margin-top: 2px;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
}

.field-calibration-panel__chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.field-calibration-panel__form :deep(.el-form-item) {
  margin-bottom: 10px;
}

.field-calibration-panel__form :deep(.el-select),
.field-calibration-panel__form :deep(.el-input),
.field-calibration-panel__form :deep(.el-input-number) {
  width: 100%;
}

.field-calibration-panel__inline > * {
  flex: 1 1 0;
  min-width: 0;
}

.roi-validation-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 12px;
}

.roi-validation-list__item {
  padding: 8px 10px;
  border: 1px solid #fed7aa;
  border-radius: 8px;
  background: #fff7ed;
  color: #9a3412;
  font-size: 12px;
  line-height: 1.5;
}

.roi-editor__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 12px;
}

.roi-editor__full {
  grid-column: 1 / -1;
}

.alarm-rules {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid #e2e8f0;
}

.alarm-rule-coverage-panel {
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid #ddd6fe;
  border-radius: 8px;
  background: #f5f3ff;
}

.alarm-rule-coverage-panel__head,
.alarm-rule-coverage-panel__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.alarm-rule-coverage-panel__title {
  color: #0f172a;
  font-size: 14px;
  font-weight: 700;
}

.alarm-rule-coverage-panel__meta {
  margin-top: 2px;
  color: #64748b;
  font-size: 12px;
}

.alarm-rule-coverage-panel__stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-top: 10px;
}

.alarm-rule-coverage-panel__stats > div {
  padding: 8px 10px;
  border: 1px solid #ede9fe;
  border-radius: 8px;
  background: #ffffff;
}

.alarm-rule-coverage-panel__stats span {
  display: block;
  color: #64748b;
  font-size: 12px;
}

.alarm-rule-coverage-panel__stats strong {
  display: block;
  margin-top: 2px;
  color: #0f172a;
  font-size: 16px;
}

.alarm-rule-coverage-panel__actions {
  justify-content: flex-end;
  margin-top: 10px;
}

.alarm-rule-coverage-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 10px;
}

.alarm-rule-coverage-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px 10px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
  cursor: pointer;
}

.alarm-rule-coverage-row--missing {
  border-color: #fde68a;
  background: #fffbeb;
}

.alarm-rule-coverage-row--invalid {
  border-color: #fecaca;
  background: #fff7ed;
}

.alarm-rule-coverage-row__name {
  color: #0f172a;
  font-size: 13px;
  font-weight: 600;
}

.alarm-rule-coverage-row__meta,
.alarm-rule-coverage-row__detail {
  color: #64748b;
  font-size: 12px;
}

.alarm-rule-coverage-row__detail {
  grid-column: 1 / -1;
}

.alarm-rules__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.alarm-rules__title {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.alarm-rules__actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.alarm-rule-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.alarm-rule-row {
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
}

.alarm-rule-row__top,
.alarm-rule-row__fields {
  display: grid;
  grid-template-columns: 64px minmax(120px, 1.2fr) minmax(120px, 1fr) minmax(110px, 0.8fr) auto;
  gap: 8px;
  align-items: center;
}

.alarm-rule-row__fields {
  grid-template-columns: repeat(3, minmax(90px, 1fr)) minmax(90px, 0.8fr) minmax(90px, 0.8fr) minmax(140px, 1.2fr);
  margin-top: 8px;
}

.alarm-rule-row :deep(.el-input-number) {
  width: 100%;
}

.hsv-inputs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  width: 100%;
}

.hsv-inputs :deep(.el-input-number) {
  width: 100%;
}

.preview-status {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.baseline-status,
.baseline-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.baseline-actions__hint {
  font-size: 12px;
  color: #64748b;
}

.capture-project-row {
  display: flex;
  gap: 10px;
  width: 100%;
  align-items: center;
  flex-wrap: wrap;
}

.capture-project-row__select {
  flex: 1 1 280px;
}

.capture-project-row__labels {
  float: right;
  margin-left: 12px;
  color: #94a3b8;
  font-size: 12px;
}

.preview-status__meta,
.copy-dialog__hint {
  font-size: 12px;
  color: #64748b;
}

.copy-dialog__mode {
  margin-bottom: 12px;
}

.copy-dialog__quick-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
}

.copy-dialog__option {
  margin-top: 12px;
}

.copy-dialog__mapping {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid #e2e8f0;
}

.copy-dialog__mapping-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.copy-dialog__mapping-list {
  display: grid;
  gap: 8px;
  margin-top: 10px;
}

.copy-dialog__mapping-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(220px, 0.9fr);
  gap: 10px;
  align-items: center;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #ffffff;
}

.copy-dialog__mapping-source {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.copy-dialog__mapping-source span {
  color: #64748b;
  font-size: 12px;
}

.copy-dialog__mapping-select {
  width: 100%;
}

.copy-dialog__result {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid #e2e8f0;
}

.copy-dialog__result-header,
.copy-dialog__result-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.copy-dialog__result-message {
  margin-top: 6px;
  font-size: 12px;
  color: #475569;
}

.copy-dialog__result-list {
  display: grid;
  gap: 8px;
  margin-top: 10px;
}

.copy-dialog__result-row {
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
}

.copy-dialog__result-row > div {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.copy-dialog__result-row span {
  color: #64748b;
  font-size: 12px;
}

.debug-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.debug-summary__item {
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
}

.debug-summary__label {
  font-size: 12px;
  color: #64748b;
}

.debug-summary__value {
  margin-top: 6px;
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
}

.copy-dialog__list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 16px;
}

@media (max-width: 1200px) {
  .roi-wizard-steps {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .alarm-rule-row__top,
  .alarm-rule-row__fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .switch-state-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .template-apply-preview__stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .template-apply-preview__steps,
  .template-apply-preview__items,
  .template-calibration-list,
  .alarm-rule-coverage-list {
    grid-template-columns: 1fr;
  }

  .template-calibration-panel__stats,
  .alarm-rule-coverage-panel__stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .copy-dialog__mapping-row {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 900px) {
  .page-header, .header-main, .header-actions { flex-wrap: wrap; }
  .page-header { gap: 12px; }
  .header-actions { margin-bottom: 12px; }
}

@media (max-width: 600px) {
  .roi-editor__grid, .field-calibration-panel__form { grid-template-columns: minmax(0, 1fr); }
  .cabinet-identity-panel__fields { grid-template-columns: minmax(0, 1fr); }
}
</style>



