<template>
  <div class="page-container">
    <div class="page-header">
      <div class="header-main">
        <el-button @click="$router.back()">
          <el-icon><Back /></el-icon>
          Back
        </el-button>
        <h2 class="page-title">{{ camera?.name || 'Camera Detail' }}</h2>
        <el-tag v-if="camera" :type="getStatusTag(camera.status)">{{ getStatusText(camera.status) }}</el-tag>
      </div>
      <div v-if="camera" class="header-actions">
        <el-button @click="refreshDetail">Refresh</el-button>
        <el-button v-if="camera.status !== 'analyzing'" type="success" @click="startAnalysis">Start Analysis</el-button>
        <el-button v-else type="warning" @click="stopAnalysis">Stop Analysis</el-button>
        <el-button @click="captureAnnotationSample">Capture Sample</el-button>
        <el-button @click="openAnnotationWorkspace">Annotation Queue</el-button>
        <el-button @click="openCopyDialog">Copy ROI</el-button>
      </div>
    </div>

    <el-row v-if="camera" :gutter="20">
      <el-col :span="14">
        <div class="chart-container">
          <div class="chart-title">Latest Snapshot</div>
          <div class="snapshot-box">
            <div v-if="snapshotSrc" class="snapshot-stage">
              <img
                ref="snapshotImage"
                :src="snapshotSrc"
                alt="camera snapshot"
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
              </div>
            </div>
            <el-empty v-else :description="snapshotEmptyText" />
          </div>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI Runtime</div>
          <div v-if="hasRoiResults" class="runtime-sections">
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
                      <div class="runtime-name">{{ item.roi_name || item.roi_id }}</div>
                      <div class="runtime-meta">{{ getRoiTypeText(item.roi_type) }}</div>
                    </div>
                    <el-tag size="small" :type="getSeverityTagType(item.severity)">
                      {{ getSeverityText(item.severity) }}
                    </el-tag>
                  </div>
                  <div class="runtime-grid">
                    <div>Value: {{ formatRoiValue(item.value) }}</div>
                    <div>Threshold: {{ formatThresholdRange(item) }}</div>
                    <div>State: {{ formatState(item) }}</div>
                    <div>Confirmation: {{ formatConfirmation(item) }}</div>
                    <div>Quality: {{ getQualityText(item) }}</div>
                    <div>Severity: {{ getSeverityText(item.severity) }}</div>
                  </div>
                  <div v-if="getRoiRuntimeHint(item)" class="runtime-diagnostic">
                    {{ getRoiRuntimeHint(item) }}
                  </div>
                </div>
              </div>
              <el-empty v-else :description="`No ${section.label} data`" />
            </section>
          </div>
          <el-empty v-else description="No ROI runtime data" />
        </div>
      </el-col>

      <el-col :span="10">
        <div class="chart-container">
          <div class="chart-title">Camera Info</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="Name">{{ camera.name }}</el-descriptions-item>
            <el-descriptions-item label="IP">{{ camera.ip || '-' }}</el-descriptions-item>
            <el-descriptions-item label="Type">{{ getCameraTypeText(camera.camera_type) }}</el-descriptions-item>
            <el-descriptions-item label="Room">{{ camera.room || '-' }}</el-descriptions-item>
            <el-descriptions-item label="Room Type">{{ getRoomTypeLabel(camera.config?.room_type) }}</el-descriptions-item>
            <el-descriptions-item label="Risk Profile">{{ getRiskProfileLabel(camera.config?.risk_profile) }}</el-descriptions-item>
            <el-descriptions-item label="Location">{{ camera.location || '-' }}</el-descriptions-item>
            <el-descriptions-item label="RTSP">{{ camera.rtsp_sub || camera.rtsp_url || '-' }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">Scene Template</div>
          <el-form :model="sceneForm" label-width="110px" class="scene-form">
            <el-form-item label="Scene Name">
              <el-input v-model="sceneForm.scene_name" placeholder="Example: A01 Power Cabinet" />
            </el-form-item>
            <el-form-item label="Cabinet Name">
              <el-input v-model="sceneForm.cabinet_name" placeholder="Example: Cabinet 1" />
            </el-form-item>
            <el-form-item label="Primary Task">
              <el-select v-model="sceneForm.primary_task" clearable placeholder="Select a task">
                <el-option label="Cabinet Status" value="cabinet-status" />
                <el-option label="Fire / Water" value="fire-water" />
                <el-option label="Meter Reading" value="meter-reading" />
                <el-option label="Custom" value="custom" />
              </el-select>
            </el-form-item>
            <el-form-item label="Notes">
              <el-input
                v-model="sceneForm.scene_notes"
                type="textarea"
                :rows="3"
                placeholder="Describe what this camera should watch and which ROI outputs matter most."
              />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="saveSceneTemplate">Save Template</el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">Analysis Stats</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="Frames Read">{{ stats?.frames_read ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="Frames Analyzed">{{ stats?.frames_analyzed ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="Alerts Triggered">{{ stats?.alerts_triggered ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="Uptime">{{ formatUptime(stats?.uptime) }}</el-descriptions-item>
            <el-descriptions-item label="Model">{{ stats?.model_loaded ? 'Loaded' : 'Not Loaded' }}</el-descriptions-item>
            <el-descriptions-item label="Critical Mode">{{ stats?.critical_mode ? 'On' : 'Off' }}</el-descriptions-item>
            <el-descriptions-item label="Analyze Interval">{{ formatInterval(stats?.effective_analyze_interval) }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI Preview</div>
          <el-form label-width="120px">
            <el-form-item label="Duration (sec)">
              <el-input-number v-model="previewDuration" :min="15" :max="300" :step="15" />
            </el-form-item>
            <el-form-item label="Status">
              <div class="preview-status">
                <el-tag :type="previewState?.preview_active ? 'warning' : 'info'">
                  {{ previewState?.preview_active ? 'Running' : 'Idle' }}
                </el-tag>
                <span v-if="previewState?.expires_at" class="preview-status__meta">
                  Ends at {{ formatTime(previewState.expires_at) }}
                </span>
              </div>
            </el-form-item>
            <el-form-item>
              <el-button type="warning" @click="startPreview">Start Preview</el-button>
              <el-button :disabled="!previewState?.preview_active" @click="clearPreview">Stop Preview</el-button>
            </el-form-item>
          </el-form>

          <div class="debug-summary">
            <div class="debug-summary__item">
              <div class="debug-summary__label">Abnormal ROI</div>
              <div class="debug-summary__value">{{ roiDebugSummary.abnormalCount }}</div>
            </div>
            <div class="debug-summary__item">
              <div class="debug-summary__label">Warning / Critical</div>
              <div class="debug-summary__value">{{ roiDebugSummary.warningCount }} / {{ roiDebugSummary.criticalCount }}</div>
            </div>
            <div class="debug-summary__item">
              <div class="debug-summary__label">Quality Issues</div>
              <div class="debug-summary__value">{{ roiDebugSummary.qualityIssueCount }}</div>
            </div>
          </div>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">Reliability Config</div>
          <el-form :model="reliabilityConfig" label-width="140px">
            <el-form-item label="Critical Mode">
              <el-switch v-model="reliabilityConfig.critical_mode" />
            </el-form-item>
            <el-form-item label="Alarm Latency (sec)">
              <el-input-number v-model="reliabilityConfig.target_alarm_latency_seconds" :min="1" :max="10" :step="0.5" />
            </el-form-item>
            <el-form-item label="Fire Frames">
              <el-input-number v-model="reliabilityConfig.fire_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="Smoke Frames">
              <el-input-number v-model="reliabilityConfig.smoke_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="Water Frames">
              <el-input-number v-model="reliabilityConfig.water_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="Intrusion Frames">
              <el-input-number v-model="reliabilityConfig.intrusion_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="Indicator Frames">
              <el-input-number v-model="reliabilityConfig.indicator_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="Meter Frames">
              <el-input-number v-model="reliabilityConfig.meter_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="Recovery Frames">
              <el-input-number v-model="reliabilityConfig.recovery_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="ROI Diagnostics">
              <el-switch v-model="reliabilityConfig.enable_roi_diagnostics" />
            </el-form-item>
            <el-form-item label="Fire Min Area">
              <el-input-number v-model="reliabilityConfig.fire_min_area_ratio" :min="0" :max="1" :step="0.001" :precision="3" />
            </el-form-item>
            <el-form-item label="Smoke Min Area">
              <el-input-number v-model="reliabilityConfig.smoke_min_area_ratio" :min="0" :max="1" :step="0.001" :precision="3" />
            </el-form-item>
            <el-form-item label="Dark Threshold">
              <el-input-number v-model="reliabilityConfig.roi_dark_threshold" :min="0" :max="255" />
            </el-form-item>
            <el-form-item label="Bright Threshold">
              <el-input-number v-model="reliabilityConfig.roi_bright_threshold" :min="0" :max="255" />
            </el-form-item>
            <el-form-item label="Blur Threshold">
              <el-input-number v-model="reliabilityConfig.roi_blur_threshold" :min="0" :max="500" :step="5" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="saveReliabilityConfig">Save Config</el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI Configuration</div>

          <div v-if="waterAcceptanceRemediation.hasTarget" class="remediation-banner">
            <div class="remediation-banner__title">Water Remediation Target</div>
            <div class="remediation-banner__meta">
              <span v-if="waterAcceptanceRemediation.room">Room {{ waterAcceptanceRemediation.room }}</span>
              <span v-if="waterAcceptanceRemediation.roiId"> | ROI {{ waterAcceptanceRemediation.roiId }}</span>
              <span v-if="waterAcceptanceRemediation.issueCode"> | {{ getWaterAcceptanceRemediationIssueText(waterAcceptanceRemediation.issueCode) }}</span>
            </div>
          </div>

          <div v-if="remediationCompletionNotice?.resolved" class="remediation-completion">
            <div>
              <div class="remediation-completion__title">
                {{ remediationCompletionNotice.roomCleared ? 'Room Remediation Cleared' : 'Remediation Updated' }}
              </div>
              <div class="remediation-completion__meta">
                <span v-if="remediationCompletionNotice.roomCleared">
                  All room remediation targets are cleared. Open the room summary or saved reports to finish closeout.
                </span>
                <span v-else-if="remediationCompletionNotice.remainingCount > 0">
                  Current target cleared. {{ remediationCompletionNotice.remainingCount }} room targets remain.
                </span>
                <span v-else>
                  Current target cleared. No remaining room targets.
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
                Open Next
              </el-button>
              <el-button
                v-if="remediationCompletionNotice.roomCleared"
                size="small"
                type="success"
                plain
                @click="openWaterAcceptanceRoomCloseout('summary')"
              >
                Acceptance Summary
              </el-button>
              <el-button
                v-if="remediationCompletionNotice.roomCleared"
                size="small"
                plain
                @click="openWaterAcceptanceRoomCloseout('history')"
              >
                Saved Reports
              </el-button>
              <el-button size="small" plain @click="openWaterAcceptanceRoomScope">Room Cameras</el-button>
              <el-button size="small" @click="clearWaterAcceptanceRemediationCompletionNotice">Dismiss</el-button>
            </div>
          </div>

          <div v-if="waterAcceptanceRemediationQueue.hasQueue && !remediationCompletionNotice?.resolved" class="remediation-queue">
            <div>
              <div class="remediation-queue__title">Room Remediation Queue</div>
              <div class="remediation-queue__meta">
                {{ waterAcceptanceRemediationQueue.room || waterAcceptanceRemediation.room }}
                | {{ waterAcceptanceRemediationQueue.currentIndex >= 0 ? waterAcceptanceRemediationQueue.currentIndex + 1 : '-' }}/{{ waterAcceptanceRemediationQueue.total }}
              </div>
            </div>
            <div class="remediation-queue__actions">
              <el-button size="small" plain @click="openWaterAcceptanceRoomScope">Room Cameras</el-button>
              <el-button
                size="small"
                :disabled="!waterAcceptanceRemediationQueue.previousTarget"
                @click="openWaterAcceptanceQueueTarget(waterAcceptanceRemediationQueue.previousTarget)"
              >
                Previous
              </el-button>
              <el-button
                size="small"
                type="primary"
                :disabled="!waterAcceptanceRemediationQueue.nextTarget"
                @click="openWaterAcceptanceQueueTarget(waterAcceptanceRemediationQueue.nextTarget)"
              >
                Next
              </el-button>
            </div>
          </div>

          <div class="roi-toolbar">
            <el-switch v-model="drawMode" active-text="Draw Mode" inactive-text="Draw Off" />
            <el-radio-group v-model="roiType" size="small">
              <el-radio-button value="indicator">Indicator</el-radio-button>
              <el-radio-button value="meter">Meter</el-radio-button>
              <el-radio-button value="switch">Switch</el-radio-button>
              <el-radio-button value="water_leak">Water Leak</el-radio-button>
            </el-radio-group>
          </div>

          <div class="roi-list">
            <div v-if="activeRois.length === 0" class="roi-empty">No ROI</div>
            <div
              v-for="(roi, index) in activeRois"
              :key="roi.id || `${roiType}-${index}`"
              class="roi-item"
              :class="{ 'roi-item--active': selectedRoiId === roi.id }"
              @click="selectRoi(roi.id || `${roiType}-${index}`)"
            >
              <div>
                <div class="roi-name">{{ roi.name || `ROI ${index + 1}` }}</div>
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
                <el-button text type="danger" size="small" @click.stop="removeRoi(index)">Delete</el-button>
              </div>
            </div>
          </div>

          <div v-if="selectedRoiDraft" class="roi-editor">
            <div class="roi-editor__title">ROI Settings</div>
            <el-form :model="selectedRoiDraft" label-width="110px" size="small">
              <div class="roi-editor__grid">
                <el-form-item label="Name">
                  <el-input v-model="selectedRoiDraft.name" />
                </el-form-item>
                <el-form-item label="Enabled">
                  <el-switch v-model="selectedRoiDraft.enabled" />
                </el-form-item>
                <el-form-item label="X">
                  <el-input-number v-model="selectedRoiDraft.x" :min="0" />
                </el-form-item>
                <el-form-item label="Y">
                  <el-input-number v-model="selectedRoiDraft.y" :min="0" />
                </el-form-item>
                <el-form-item label="Width">
                  <el-input-number v-model="selectedRoiDraft.width" :min="1" />
                </el-form-item>
                <el-form-item label="Height">
                  <el-input-number v-model="selectedRoiDraft.height" :min="1" />
                </el-form-item>

                <template v-if="roiType === 'indicator'">
                  <el-form-item label="On Meaning">
                    <el-input v-model="selectedRoiDraft.on_meaning" placeholder="Example: Running" />
                  </el-form-item>
                  <el-form-item label="Off Meaning">
                    <el-input v-model="selectedRoiDraft.off_meaning" placeholder="Example: Stopped / Power Loss" />
                  </el-form-item>
                  <el-form-item label="Blink Meaning">
                    <el-input v-model="selectedRoiDraft.blink_meaning" placeholder="Example: Alarm Active" />
                  </el-form-item>
                  <el-form-item label="Normal State">
                    <el-select v-model="selectedRoiDraft.normal_state" clearable placeholder="Select a normal state">
                      <el-option label="On" value="on" />
                      <el-option label="Off" value="off" />
                      <el-option label="Blink" value="blink" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="Brightness Min">
                    <el-input-number v-model="selectedRoiDraft.brightness_min" :min="0" :max="255" />
                  </el-form-item>
                  <el-form-item label="Alarm Severity">
                    <el-select v-model="selectedRoiDraft.alarm_severity" placeholder="Select severity">
                      <el-option label="Info" value="info" />
                      <el-option label="Warning" value="warning" />
                      <el-option label="Critical" value="critical" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="Threshold Min">
                    <el-input-number v-model="selectedRoiDraft.threshold_min" />
                  </el-form-item>
                  <el-form-item label="Threshold Max">
                    <el-input-number v-model="selectedRoiDraft.threshold_max" />
                  </el-form-item>
                </template>

                <template v-else-if="roiType === 'meter'">
                  <el-form-item label="Meter Type">
                    <el-select v-model="selectedRoiDraft.meter_type">
                      <el-option label="Analog Pointer" value="analog" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="Unit">
                    <el-input v-model="selectedRoiDraft.unit" placeholder="A / V / MPa" />
                  </el-form-item>
                  <el-form-item label="Scale Min">
                    <el-input-number v-model="selectedRoiDraft.scale_min" />
                  </el-form-item>
                  <el-form-item label="Scale Max">
                    <el-input-number v-model="selectedRoiDraft.scale_max" />
                  </el-form-item>
                  <el-form-item label="Center X">
                    <el-input-number v-model="selectedRoiDraft.center_x" :min="0" />
                  </el-form-item>
                  <el-form-item label="Center Y">
                    <el-input-number v-model="selectedRoiDraft.center_y" :min="0" />
                  </el-form-item>
                  <el-form-item label="Angle Min">
                    <el-input-number v-model="selectedRoiDraft.angle_min" />
                  </el-form-item>
                  <el-form-item label="Angle Max">
                    <el-input-number v-model="selectedRoiDraft.angle_max" />
                  </el-form-item>
                  <el-form-item label="Needle HSV Low" class="roi-editor__full">
                    <div class="hsv-inputs">
                      <el-input-number
                        v-model="selectedRoiDraft.needle_hsv_lower[0]"
                        aria-label="Needle HSV Low H"
                        :min="0"
                        :max="179"
                      />
                      <el-input-number
                        v-model="selectedRoiDraft.needle_hsv_lower[1]"
                        aria-label="Needle HSV Low S"
                        :min="0"
                        :max="255"
                      />
                      <el-input-number
                        v-model="selectedRoiDraft.needle_hsv_lower[2]"
                        aria-label="Needle HSV Low V"
                        :min="0"
                        :max="255"
                      />
                    </div>
                  </el-form-item>
                  <el-form-item label="Needle HSV High" class="roi-editor__full">
                    <div class="hsv-inputs">
                      <el-input-number
                        v-model="selectedRoiDraft.needle_hsv_upper[0]"
                        aria-label="Needle HSV High H"
                        :min="0"
                        :max="179"
                      />
                      <el-input-number
                        v-model="selectedRoiDraft.needle_hsv_upper[1]"
                        aria-label="Needle HSV High S"
                        :min="0"
                        :max="255"
                      />
                      <el-input-number
                        v-model="selectedRoiDraft.needle_hsv_upper[2]"
                        aria-label="Needle HSV High V"
                        :min="0"
                        :max="255"
                      />
                    </div>
                  </el-form-item>
                  <el-form-item label="Normal Min">
                    <el-input-number v-model="selectedRoiDraft.normal_min" />
                  </el-form-item>
                  <el-form-item label="Normal Max">
                    <el-input-number v-model="selectedRoiDraft.normal_max" />
                  </el-form-item>
                  <el-form-item label="Warning Min">
                    <el-input-number v-model="selectedRoiDraft.warning_min" />
                  </el-form-item>
                  <el-form-item label="Warning Max">
                    <el-input-number v-model="selectedRoiDraft.warning_max" />
                  </el-form-item>
                  <el-form-item label="Alarm Min">
                    <el-input-number v-model="selectedRoiDraft.threshold_min" />
                  </el-form-item>
                  <el-form-item label="Alarm Max">
                    <el-input-number v-model="selectedRoiDraft.threshold_max" />
                  </el-form-item>
                  <el-form-item label="Display Precision">
                    <el-input-number v-model="selectedRoiDraft.display_precision" :min="0" :max="3" />
                  </el-form-item>
                </template>

                <template v-else-if="roiType === 'switch'">
                  <el-form-item label="Switch Type">
                    <el-select v-model="selectedRoiDraft.switch_type">
                      <el-option label="Selector" value="selector" />
                      <el-option label="Breaker" value="breaker" />
                      <el-option label="Toggle" value="toggle" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="Detect Mode">
                    <el-select v-model="selectedRoiDraft.detect_mode">
                      <el-option label="Angle" value="angle" />
                      <el-option label="Endpoint" value="endpoint" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="Center X">
                    <el-input-number v-model="selectedRoiDraft.center_x" :min="0" />
                  </el-form-item>
                  <el-form-item label="Center Y">
                    <el-input-number v-model="selectedRoiDraft.center_y" :min="0" />
                  </el-form-item>
                  <el-form-item label="Angle Min">
                    <el-input-number v-model="selectedRoiDraft.angle_min" />
                  </el-form-item>
                  <el-form-item label="Angle Max">
                    <el-input-number v-model="selectedRoiDraft.angle_max" />
                  </el-form-item>
                  <el-form-item label="Normal State">
                    <el-input v-model="selectedRoiDraft.normal_state" placeholder="Example: auto" />
                  </el-form-item>
                  <el-form-item label="Alarm Severity">
                    <el-select v-model="selectedRoiDraft.alarm_severity" placeholder="Select severity">
                      <el-option label="Info" value="info" />
                      <el-option label="Warning" value="warning" />
                      <el-option label="Critical" value="critical" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="Label Hint" class="roi-editor__full">
                    <el-input v-model="selectedRoiDraft.label_hint" placeholder="Example: Auto / Manual, On / Off" />
                  </el-form-item>
                  <el-form-item label="State Anchors" class="roi-editor__full">
                    <el-input
                      v-model="selectedRoiDraft.states_text"
                      type="textarea"
                      :rows="6"
                      placeholder="[{&quot;code&quot;:&quot;auto&quot;,&quot;label&quot;:&quot;Auto&quot;,&quot;angle&quot;:90},{&quot;code&quot;:&quot;manual&quot;,&quot;label&quot;:&quot;Manual&quot;,&quot;angle&quot;:270}]"
                    />
                  </el-form-item>
                </template>

                <template v-else>
                  <el-form-item label="Diff Threshold">
                    <el-input-number v-model="selectedRoiDraft.diff_threshold" :min="1" :max="255" />
                  </el-form-item>
                  <el-form-item label="Change Ratio Threshold">
                    <el-input-number
                      v-model="selectedRoiDraft.change_ratio_threshold"
                      :min="0.01"
                      :max="1"
                      :step="0.01"
                      :precision="2"
                    />
                  </el-form-item>
                  <el-form-item label="Alarm Severity">
                    <el-select v-model="selectedRoiDraft.alarm_severity" placeholder="Select severity">
                      <el-option label="Info" value="info" />
                      <el-option label="Warning" value="warning" />
                      <el-option label="Critical" value="critical" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="Baseline Status">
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
                  <el-form-item label="Baseline Actions" class="roi-editor__full">
                    <div class="baseline-actions">
                      <el-button :disabled="camera.status !== 'analyzing'" @click="captureWaterLeakBaseline">
                        {{ getWaterLeakBaselineActionText(selectedRoiDraft) }}
                      </el-button>
                      <el-button v-if="selectedRoiDraft.baseline_captured_at" @click="clearWaterLeakBaseline">
                        Clear Baseline
                      </el-button>
                      <span class="baseline-actions__hint">
                        Save ROI first, then collect a baseline while the camera is analyzing. Baseline clearing is immediate.
                      </span>
                    </div>
                  </el-form-item>
                </template>
              </div>
            </el-form>
          </div>

          <el-empty v-else description="Select an ROI to edit semantics and calibration." />
          <el-button type="primary" size="small" @click="saveRois">Save ROI</el-button>
        </div>
      </el-col>
    </el-row>

    <el-dialog v-model="copyDialogVisible" title="Copy ROI Profile" width="480px">
      <div class="copy-dialog__hint">
        Select one or more target cameras. The current camera ROI configuration will be copied to them.
      </div>
      <el-checkbox-group v-model="copyTargetIds" class="copy-dialog__list">
        <el-checkbox v-for="item in copyCandidates" :key="item.id" :label="item.id">
          {{ item.name }} / {{ item.room || '-' }}
        </el-checkbox>
      </el-checkbox-group>
      <template #footer>
        <el-button @click="copyDialogVisible = false">Cancel</el-button>
        <el-button type="primary" @click="submitCopy">Copy</el-button>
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
import { cameraApi } from '@/utils/api'
import { useOperationsStore } from '@/stores/operations'
import { getRiskProfileLabel, getRoomTypeLabel } from '@/utils/cameraRiskProfiles'
import {
  buildCameraDetailPollingPlan,
  buildCameraDetailRoiPayload,
  buildSceneConfigPatch,
  createSingleFlightRunner,
  MONITOR_REALTIME_EVENT,
  formatRoiValue,
  formatThresholdRange,
  getRoiRuntimeHint,
  getSeverityBorderColor,
  getSeverityFillColor,
  getWaterLeakBaselineActionText,
  getWaterLeakBaselineText,
  isCameraDetailNotFoundError,
  getSeverityTagType,
  getSeverityText,
  shouldFetchCameraRuntime,
  sortRoiResults,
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
const operationsStore = useOperationsStore()

const camera = ref(null)
const stats = ref(null)
const roiResults = ref([])
const snapshotSrc = ref('')
const drawMode = ref(false)
const roiType = ref('indicator')
const currentRect = ref(null)
const sceneForm = ref(buildSceneConfigPatch())
const indicatorRois = ref([])
const meterRois = ref([])
const switchRois = ref([])
const waterLeakRois = ref([])
const dragStart = ref(null)
const selectedRoiId = ref('')
const imageMetrics = ref({ displayWidth: 0, displayHeight: 0, naturalWidth: 0, naturalHeight: 0 })
const reliabilityConfig = ref(buildDefaultReliabilityConfig())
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
const copyDialogVisible = ref(false)
const copyTargetIds = ref([])
const copyCandidates = ref([])
const remediationCompletionCheckRequested = ref(false)
const remediationCompletionNotice = ref(null)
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

const activeRois = computed(() => getRoiCollection())
const hasRoiResults = computed(() => roiResultSections.value.some(section => section.items.length > 0))
const selectedRoiDraft = computed(() => activeRois.value.find(item => item.id === selectedRoiId.value) || null)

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
      label: 'Indicator',
      items: roiResults.value.filter(item => item.roi_type === 'indicator')
    },
    {
      key: 'meter',
      label: 'Meter',
      items: roiResults.value.filter(item => item.roi_type === 'meter')
    },
    {
      key: 'switch',
      label: 'Switch',
      items: roiResults.value.filter(item => item.roi_type === 'switch')
    },
    {
      key: 'water_leak',
      label: 'Water Leak',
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
    warningCount: items.filter(item => item.severity === 'warning').length,
    criticalCount: items.filter(item => ['error', 'critical'].includes(item.severity)).length,
    qualityIssueCount: items.filter(item => item.quality_ok === false).length
  }
})

function buildDefaultReliabilityConfig() {
  return {
    critical_mode: false,
    target_alarm_latency_seconds: 3.0,
    fire_confirmation_frames: 2,
    smoke_confirmation_frames: 2,
    water_confirmation_frames: 2,
    intrusion_confirmation_frames: 2,
    indicator_confirmation_frames: 3,
    meter_confirmation_frames: 3,
    recovery_confirmation_frames: 2,
    enable_roi_diagnostics: false,
    fire_min_area_ratio: 0,
    smoke_min_area_ratio: 0,
    roi_dark_threshold: 10,
    roi_bright_threshold: 245,
    roi_blur_threshold: 0
  }
}

function syncReliabilityConfig(config) {
  reliabilityConfig.value = {
    ...buildDefaultReliabilityConfig(),
    ...(config || {})
  }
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
    indicator: 'Indicator',
    meter: 'Meter',
    switch: 'Switch',
    water_leak: 'Water Leak'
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
    blink_enabled: Boolean(roi.blink_enabled),
    blink_min_hz: Number(roi.blink_min_hz ?? 0),
    blink_max_hz: Number(roi.blink_max_hz ?? 0),
    threshold_min: roi.threshold_min ?? null,
    threshold_max: roi.threshold_max ?? null,
    on_meaning: roi.on_meaning || '',
    off_meaning: roi.off_meaning || '',
    blink_meaning: roi.blink_meaning || '',
    normal_state: roi.normal_state || '',
    alarm_severity: roi.alarm_severity || 'warning'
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
    scale_min: Number(roi.scale_min ?? 0),
    scale_max: Number(roi.scale_max ?? 100),
    threshold_min: roi.threshold_min ?? null,
    threshold_max: roi.threshold_max ?? null,
    unit: roi.unit || '',
    center_x: Number(centerX ?? 0),
    center_y: Number(centerY ?? 0),
    angle_min: roi.angle_min ?? null,
    angle_max: roi.angle_max ?? null,
    normal_min: roi.normal_min ?? null,
    normal_max: roi.normal_max ?? null,
    warning_min: roi.warning_min ?? null,
    warning_max: roi.warning_max ?? null,
    needle_hsv_lower: Array.isArray(roi.needle_hsv_lower) ? [...roi.needle_hsv_lower] : [],
    needle_hsv_upper: Array.isArray(roi.needle_hsv_upper) ? [...roi.needle_hsv_upper] : [],
    display_precision: Number(roi.display_precision ?? 0)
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
    alarm_severity: roi.alarm_severity || 'warning',
    label_hint: roi.label_hint || ''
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
      states: []
    }, index)
  }

  if (kind === 'water_leak') {
    return hydrateWaterLeakRoi(roiBase, index)
  }

  return hydrateIndicatorRoi(roiBase, index)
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
  if (!drawMode.value || !snapshotSrc.value) {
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

  const draft = createRoiDraft(roiType.value, rect, activeRois.value.length)
  activeRois.value.push(draft)
  selectedRoiId.value = draft.id
}

function removeRoi(index) {
  const [removed] = activeRois.value.splice(index, 1)
  if (removed?.id && removed.id === selectedRoiId.value) {
    selectedRoiId.value = activeRois.value[Math.max(0, index - 1)]?.id || ''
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

function findInvalidSwitchStateConfig() {
  return switchRois.value.find(roi => {
    if (typeof roi.states_text !== 'string' || !roi.states_text.trim()) {
      return false
    }
    try {
      const parsed = JSON.parse(roi.states_text)
      return !Array.isArray(parsed)
    } catch {
      return true
    }
  }) || null
}

function applyRoiResults(items = []) {
  roiResults.value = items.map(item => ({ ...item }))

  if (!roiResults.value.length) {
    selectedRoiId.value = ''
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
    statsUnavailable: liveAvailability.value.statsUnavailable
  })

  if (!plan.shouldPoll) {
    return
  }

  if (plan.pollSnapshot) {
    snapshotTimer = window.setInterval(() => {
      loadSnapshot({ silent: true }).catch(() => null)
    }, 500)
  }

  if (plan.pollStats) {
    runtimeTimer = window.setInterval(() => {
      Promise.all([loadStats({ silent: true }), loadRoiResults({ silent: true })]).catch(() => null)
    }, 3000)
  }
}

function handleVisibilityChange() {
  syncLiveTimers()
}

async function loadCamera() {
  camera.value = await cameraApi.get(route.params.id)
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
  try {
    const response = await cameraApi.getRoiResults(route.params.id, { skipErrorLog: Boolean(options.silent) })
    applyRoiResults(response?.items || [])
  } catch (error) {
    applyRoiResults([])
    if (isCameraDetailNotFoundError(error)) {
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
    ElMessage.error(error.response?.data?.detail || '閸掗攱鏌婃径杈Е')
  }
}

const refreshDetail = createSingleFlightRunner(performRefreshDetail)

async function saveReliabilityConfig() {
  try {
    await cameraApi.update(route.params.id, { config: reliabilityConfig.value })
    ElMessage.success('Reliability config saved.')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to save reliability config.')
  }
}

async function saveSceneTemplate() {
  try {
    await cameraApi.update(route.params.id, {
      config: buildSceneConfigPatch(sceneForm.value)
    })
    ElMessage.success('Scene template saved.')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to save scene template.')
  }
}

async function saveRois() {
  const invalidSwitch = findInvalidSwitchStateConfig()
  if (invalidSwitch) {
    ElMessage.error(`Switch ROI ${invalidSwitch.name || invalidSwitch.id} has invalid state anchor JSON.`)
    return
  }

  const payload = {
    indicators: buildCameraDetailRoiPayload(indicatorRois.value, 'indicator'),
    meters: buildCameraDetailRoiPayload(meterRois.value, 'meter'),
    switches: buildCameraDetailRoiPayload(switchRois.value, 'switch'),
    water_leak_rois: buildCameraDetailRoiPayload(waterLeakRois.value, 'water_leak')
  }
  const validation = validateCameraDetailRoiPayloads(payload)
  if (!validation.ok) {
    ElMessage.error(validation.message)
    return
  }

  try {
    await Promise.all([
      cameraApi.updateIndicators(route.params.id, payload.indicators),
      cameraApi.updateMeters(route.params.id, payload.meters),
      cameraApi.updateSwitches(route.params.id, payload.switches),
      cameraApi.updateWaterLeakRois(route.params.id, payload.water_leak_rois)
    ])
    requestWaterAcceptanceRemediationCompletionCheck()
    ElMessage.success('ROI configuration saved.')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to save ROI configuration.')
  }
}

async function captureWaterLeakBaseline() {
  const roi = selectedRoiDraft.value
  if (!roi || roiType.value !== 'water_leak') {
    return
  }
  if (!isPersistedWaterLeakRoi(roi)) {
    ElMessage.error('Please save this water leak ROI before capturing a baseline.')
    return
  }
  if (camera.value?.status !== 'analyzing') {
    ElMessage.error('The camera must be analyzing before baseline capture can run.')
    return
  }
  try {
    await cameraApi.captureWaterLeakBaseline(route.params.id, roi.id)
    requestWaterAcceptanceRemediationCompletionCheck()
    ElMessage.success('Water leak baseline captured.')
    await refreshDetail()
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to capture water leak baseline.')
  }
}

async function clearWaterLeakBaseline() {
  const roi = selectedRoiDraft.value
  if (!roi || roiType.value !== 'water_leak' || !roi.baseline_captured_at) {
    return
  }
  if (!isPersistedWaterLeakRoi(roi)) {
    ElMessage.error('Please save this water leak ROI before clearing its baseline.')
    return
  }

  try {
    await cameraApi.clearWaterLeakBaseline(route.params.id, roi.id)
    ElMessage.success('Water leak baseline cleared.')
    await refreshDetail()
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to clear water leak baseline.')
  }
}

async function startPreview() {
  const invalidSwitch = findInvalidSwitchStateConfig()
  if (invalidSwitch) {
    ElMessage.error(`Switch ROI ${invalidSwitch.name || invalidSwitch.id} has invalid state anchor JSON.`)
    return
  }

  const payload = {
    indicators: buildCameraDetailRoiPayload(indicatorRois.value, 'indicator'),
    meters: buildCameraDetailRoiPayload(meterRois.value, 'meter'),
    switches: buildCameraDetailRoiPayload(switchRois.value, 'switch'),
    water_leak_rois: buildCameraDetailRoiPayload(waterLeakRois.value, 'water_leak')
  }
  const validation = validateCameraDetailRoiPayloads(payload)
  if (!validation.ok) {
    ElMessage.error(validation.message)
    return
  }

  try {
    previewState.value = await cameraApi.startRoiPreview(route.params.id, {
      ...payload,
      duration_seconds: previewDuration.value
    })
    ElMessage.success('ROI preview started.')
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to start ROI preview.')
  }
}

async function clearPreview() {
  try {
    await cameraApi.clearRoiPreview(route.params.id)
    previewState.value = null
    ElMessage.success('ROI preview stopped.')
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to stop ROI preview.')
  }
}

async function captureAnnotationSample() {
  const projectId = window.prompt('Enter annotation project id')
  if (!projectId) {
    return
  }

  try {
    const item = await cameraApi.captureAnnotationSample(route.params.id, {
      project_id: projectId,
      filename: `${route.params.id}-sample.jpg`
    })
    ElMessage.success(`Sample queued: ${item.filename || item.id}`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to queue annotation sample.')
  }
}

function openAnnotationWorkspace() {
  router.push({ name: 'AnnotationWorkspace' })
}

async function openCopyDialog() {
  try {
    const cameras = await cameraApi.getAll()
    copyCandidates.value = (cameras || []).filter(item => item.id !== route.params.id)
    copyTargetIds.value = []
    copyDialogVisible.value = true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to load copy targets.')
  }
}

async function submitCopy() {
  try {
    const response = await cameraApi.copyRoiProfile(route.params.id, copyTargetIds.value)
    ElMessage.success(`Copied ROI profile to ${response.copied} camera(s).`)
    copyDialogVisible.value = false
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to copy ROI profile.')
  }
}

async function startAnalysis() {
  try {
    await cameraApi.startAnalysis(route.params.id)
    ElMessage.success('Analysis started.')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to start analysis.')
  }
}

async function stopAnalysis() {
  try {
    await cameraApi.stopAnalysis(route.params.id)
    ElMessage.success('Analysis stopped.')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to stop analysis.')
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
  const map = { online: 'Online', offline: 'Offline', analyzing: 'Analyzing', error: 'Error' }
  return map[status] || status || '-'
}

function getRoiTypeText(type) {
  const map = { indicator: 'Indicator', meter: 'Meter', switch: 'Switch', water_leak: 'Water Leak' }
  return map[type] || type || '-'
}

function getWaterAcceptanceRemediationIssueText(issueCode) {
  const map = {
    baseline_file_missing: 'Baseline file missing',
    baseline_missing: 'Baseline missing',
    no_roi: 'No water ROI configured'
  }
  return map[issueCode] || issueCode || 'Remediation'
}

function getQualityText(item) {
  if (item?.quality_ok === undefined) {
    return '-'
  }

  const map = {
    normal: 'Normal',
    too_dark: 'Too Dark',
    too_bright: 'Too Bright',
    blurry: 'Blurry',
    invalid_roi: 'Invalid ROI'
  }
  return map[item.quality_status] || item.quality_status || '-'
}

function formatConfirmation(item) {
  if (item?.required_confirmation_count === undefined) {
    return item?.confirmed ? 'Confirmed' : '-'
  }
  return `${item.confirmation_count || 0}/${item.required_confirmation_count}${item.confirmed ? ' confirmed' : ' pending'}`
}

function formatState(item) {
  if (item?.state_label) {
    return item.state_label
  }

  if (!item?.state) {
    return '-'
  }

  const map = {
    normal: 'Normal',
    on: 'On',
    off: 'Off',
    high: 'High',
    low: 'Low',
    unavailable: 'Unavailable'
  }
  return map[item.state] || item.state
}

function formatUptime(seconds) {
  if (seconds === null || seconds === undefined) {
    return '-'
  }

  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${hours}h ${minutes}m`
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

watch(() => camera.value?.status, () => {
  syncLiveTimers()
})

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

onMounted(async () => {
  window.addEventListener(MONITOR_REALTIME_EVENT, handleRealtimeEvent)
  document.addEventListener('visibilitychange', handleVisibilityChange)
  await refreshDetail()
})

onUnmounted(() => {
  clearLiveTimers()
  window.removeEventListener(MONITOR_REALTIME_EVENT, handleRealtimeEvent)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<style scoped lang="scss">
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

.scene-form :deep(.el-select),
.scene-form :deep(.el-input),
.roi-editor :deep(.el-select),
.roi-editor :deep(.el-input) {
  width: 100%;
}

.roi-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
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

.roi-editor__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 12px;
}

.roi-editor__full {
  grid-column: 1 / -1;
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

.preview-status__meta,
.copy-dialog__hint {
  font-size: 12px;
  color: #64748b;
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
</style>



