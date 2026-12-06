<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">系统设置</h2>
    </div>

    <div class="chart-container">
      <el-form :model="config" label-width="150px" v-loading="loading">
        <el-alert
          title="只读监控模式"
          description="系统只读取摄像机、声音、传感器和设备状态，生成告警与证据，不向现场设备下发启停、复位或联动控制命令。"
          type="info"
          :closable="false"
          show-icon
          class="monitoring-only-alert"
        />
        <el-divider content-position="left">服务器配置</el-divider>
        <el-form-item label="监听地址">
          <el-input v-model="config.host" placeholder="0.0.0.0" />
        </el-form-item>
        <el-form-item label="监听端口">
          <el-input-number v-model="config.port" :min="1" :max="65535" />
        </el-form-item>
        <el-form-item label="调试模式">
          <el-switch v-model="config.debug" />
        </el-form-item>
        <el-form-item label="数据库后端">
          <el-select v-model="config.database_backend">
            <el-option label="SQLite" value="sqlite" />
            <el-option label="PostgreSQL" value="postgresql" />
          </el-select>
        </el-form-item>
        <el-form-item label="SQLite 路径">
          <el-input v-model="config.db_path" placeholder="./data/monitor.db" />
        </el-form-item>
        <el-form-item label="PostgreSQL URL">
          <el-input v-model="config.database_url" placeholder="postgresql://user:password@host:5432/db" show-password />
        </el-form-item>
        <el-form-item label="迁移计划">
          <el-button :loading="migrationPlanLoading" @click="loadDatabaseMigrationPlan">查看 PostgreSQL 计划</el-button>
          <span v-if="databaseMigrationPlan.backend" class="migration-plan__summary">
            {{ databaseMigrationPlan.backend }} / {{ migrationPlanTableRows.length }} 张表
          </span>
        </el-form-item>
        <div v-if="migrationPlanTableRows.length" class="migration-plan">
          <el-table :data="migrationPlanTableRows" size="small">
            <el-table-column prop="name" label="表" width="210" />
            <el-table-column prop="columnCount" label="字段数" width="90" />
            <el-table-column prop="limitOffsetClause" label="分页语法" width="160" />
            <el-table-column prop="upsertSql" label="Upsert SQL" min-width="360" show-overflow-tooltip />
          </el-table>
        </div>
        <el-form-item label="协议插件包">
          <el-button :loading="gatewayProtocolValidationLoading" @click="loadGatewayProtocolValidation">校验插件包</el-button>
          <el-button @click="downloadGatewayProtocolValidation">下载校验报告</el-button>
          <span v-if="gatewayProtocolValidation.checked_at" class="migration-plan__summary">
            {{ gatewayProtocolValidation.ok ? '通过' : '未通过' }} / manifest {{ gatewayProtocolValidation.manifest_count || 0 }}
          </span>
        </el-form-item>
        <div v-if="gatewayProtocolValidation.checked_at" class="gateway-plugin-validation">
          <el-alert
            :title="gatewayProtocolValidation.ok ? '协议插件包校验通过' : '协议插件包需要处理'"
            :type="gatewayProtocolValidation.ok ? 'success' : 'warning'"
            :closable="false"
            show-icon
          />
          <div class="gateway-plugin-validation__meta">
            <span>目录：{{ gatewayProtocolValidation.plugin_dir || '未配置' }}</span>
            <span>运行时代码：{{ gatewayProtocolValidation.runtime_loading_enabled ? '允许' : '未允许' }}</span>
            <span>检查时间：{{ formatTime(gatewayProtocolValidation.checked_at) }}</span>
          </div>
          <el-table v-if="gatewayProtocolValidation.manifests?.length" :data="gatewayProtocolValidation.manifests" size="small">
            <el-table-column prop="manifest" label="Manifest" min-width="180" />
            <el-table-column prop="key" label="协议" min-width="150" />
            <el-table-column label="运行时" width="110">
              <template #default="{ row }">{{ row.runtime_requested ? '请求加载' : '描述符' }}</template>
            </el-table-column>
          </el-table>
          <div v-for="error in gatewayProtocolValidation.errors || []" :key="`${error.manifest}-${error.error}`" class="gateway-plugin-validation__error">
            {{ error.manifest || '配置' }}：{{ error.error }}
          </div>
        </div>

        <el-form-item label="外部 ROI 批量对比">
          <el-button :loading="externalRoiReplayLoading" @click="generateExternalRoiReplayReport">生成对比报告</el-button>
          <el-button @click="downloadExternalRoiReplayReport">下载最新报告</el-button>
          <span v-if="externalRoiReplayReport.checked_at" class="migration-plan__summary">
            {{ externalRoiReplayReport.ok ? '通过' : '未通过' }} / 样本 {{ externalRoiReplayReport.summary?.total || 0 }}
          </span>
        </el-form-item>
        <div v-if="externalRoiReplayReport.checked_at" class="gateway-plugin-validation">
          <el-alert
            :title="externalRoiReplayReport.ok ? '外部 ROI 批量对比通过' : '外部 ROI 批量对比需要处理'"
            :type="externalRoiReplayReport.ok ? 'success' : 'warning'"
            :closable="false"
            show-icon
          />
          <div class="gateway-plugin-validation__meta">
            <span>本地覆盖：{{ externalRoiReplayReport.summary?.local_compare_coverage_rate ?? 0 }}</span>
            <span>本地一致：{{ externalRoiReplayReport.summary?.local_compare_agreement_rate ?? 0 }}</span>
            <span>检查时间：{{ formatTime(externalRoiReplayReport.checked_at) }}</span>
          </div>
          <div v-for="failure in externalRoiReplayReport.failures || []" :key="failure" class="gateway-plugin-validation__error">
            {{ failure }}
          </div>
        </div>

        <el-divider content-position="left">AI 配置</el-divider>
        <el-form-item label="模型路径">
          <el-input v-model="config.model_path" placeholder="./assets/models/yolov8n.pt" />
        </el-form-item>
        <el-form-item label="火烟专项模型">
          <el-input v-model="config.fire_smoke_model_path" placeholder="./assets/models/fire-smoke.pt" />
        </el-form-item>
        <el-form-item label="使用 GPU">
          <el-switch v-model="config.use_gpu" />
        </el-form-item>
        <el-form-item label="默认分析间隔(秒)">
          <el-input-number v-model="config.analyze_interval" :min="1" :max="60" :precision="1" />
        </el-form-item>

        <el-divider content-position="left">视觉模型</el-divider>
        <el-form-item label="当前模型">
          <el-input v-model="config.visual_model_name" placeholder="暂无启用的视觉模型" readonly />
        </el-form-item>
        <el-form-item label="当前阶段">
          <el-input :model-value="activeVisualModelStageText" placeholder="暂无启用的视觉模型" readonly />
        </el-form-item>
        <el-form-item label="当前标签">
          <div class="visual-model-tags">
            <el-tag v-for="label in config.visual_model_labels" :key="label" size="small">{{ label }}</el-tag>
            <span v-if="(config.visual_model_labels || []).length === 0" class="diagnostics-empty">暂无注册标签。</span>
          </div>
        </el-form-item>
        <el-form-item label="当前指标">
          <el-input :model-value="activeVisualModelMetricSummary" placeholder="暂无指标" readonly />
        </el-form-item>
        <el-form-item label="指标路径">
          <el-input v-model="config.visual_model_metrics_path" placeholder="暂无指标" readonly />
        </el-form-item>
        <el-form-item label="模型登记">
          <div class="visual-model-list">
            <div v-for="entry in visualModelEntries" :key="entry.modelName" class="visual-model-item">
              <div class="visual-model-item__body">
                <div class="visual-model-item__title">
                  <span class="visual-model-item__name">{{ entry.modelName }}</span>
                  <el-tag size="small" :type="entry.stage === 'production' ? 'success' : 'warning'">{{ entry.stageText }}</el-tag>
                  <el-tag v-if="entry.isActive" size="small" type="primary">当前使用</el-tag>
                  <el-tag size="small" :type="entry.registrationGateTagType">{{ entry.registrationGateStatusText }}</el-tag>
                </div>
                <div class="visual-model-item__meta">{{ entry.modelPath }}</div>
                <div class="visual-model-item__meta">标签：{{ entry.labels.join(', ') || '-' }}</div>
                <div class="visual-model-item__meta">指标：{{ entry.metricSummary }}</div>
                <div class="visual-model-item__meta">注册门槛：{{ entry.registrationGateSummary }}</div>
                <div v-if="entry.registrationGateBlockText" class="visual-model-item__meta visual-model-item__meta--warning">{{ entry.registrationGateBlockText }}</div>
                <div class="visual-model-item__meta">报告：{{ entry.evaluationReportPath || '-' }}</div>
                <div class="visual-model-item__meta">现场回放：{{ entry.fieldReplayReportPath || '-' }}</div>
                <div class="visual-model-item__meta">样本覆盖：{{ entry.fieldCoverageReportPath || '-' }}</div>
                <div class="visual-model-item__meta">训练输出：{{ entry.trainingOutputDir || '-' }}</div>
              </div>
              <div class="visual-model-item__actions">
                <el-button size="small" :type="entry.isActive && entry.stage === 'pilot' ? 'warning' : 'primary'" :plain="!(entry.isActive && entry.stage === 'pilot')" @click="activateVisualModel(entry, 'pilot')">试点</el-button>
                <el-button size="small" :type="entry.isActive && entry.stage === 'production' ? 'success' : 'primary'" :plain="!(entry.isActive && entry.stage === 'production')" :disabled="!entry.canActivateProduction" @click="activateVisualModel(entry, 'production')">正式</el-button>
              </div>
            </div>
            <div v-if="visualModelEntries.length === 0" class="diagnostics-empty">暂无已注册视觉模型。</div>
            <el-button :disabled="!canRollbackVisualModel" @click="rollbackVisualModel">回滚上一模型</el-button>
          </div>
        </el-form-item>
        <el-form-item label="发布记录">
          <el-table :data="visualModelReleaseRecords" size="small" class="visual-model-release-table">
            <el-table-column prop="created_at" label="时间" min-width="170">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column prop="action" label="动作" width="100" />
            <el-table-column prop="model_name" label="模型" min-width="150" />
            <el-table-column prop="stage" label="阶段" width="110">
              <template #default="{ row }">{{ getVisualModelStageText(row.stage) }}</template>
            </el-table-column>
            <el-table-column label="来源" min-width="180">
              <template #default="{ row }">{{ row.previous_model_name || '-' }} / {{ row.previous_stage || '-' }}</template>
            </el-table-column>
            <el-table-column prop="operator" label="操作人" width="110" />
            <el-table-column prop="quality_gate_summary" label="门禁摘要" min-width="180" />
          </el-table>
        </el-form-item>
        <el-form-item label="导出数据集">
          <el-select v-model="selectedAnnotationProjectId" class="diagnostics-redaction" placeholder="标注项目">
            <el-option label="选择项目" value="" />
            <el-option v-for="project in annotationProjects" :key="project.id" :label="project.name" :value="project.id" />
          </el-select>
          <el-button :loading="datasetExporting" @click="exportAnnotationDataset">导出</el-button>
        </el-form-item>
        <el-form-item label="最新数据集">
          <el-input v-model="latestDatasetExportPath" placeholder="暂无数据集导出" readonly />
        </el-form-item>

        <el-divider content-position="left">报警配置</el-divider>
        <el-form-item label="启用语音">
          <el-switch v-model="config.enable_voice" />
        </el-form-item>
        <el-form-item label="启用推送">
          <el-switch v-model="config.enable_push" />
        </el-form-item>
        <el-form-item label="Webhook 地址">
          <el-input v-model="config.push_webhook" placeholder="https://example.com/webhook" />
        </el-form-item>
        <el-form-item label="报警截图目录">
          <el-input v-model="config.alarm_snapshot_dir" placeholder="./data/alarm_snapshots" />
        </el-form-item>
        <el-form-item label="报警冷却(秒)">
          <el-input-number v-model="config.alarm_cooldown" :min="0" :max="3600" />
        </el-form-item>
        <el-form-item label="超时提醒(分钟)">
          <el-input-number v-model="config.alarm_ack_timeout_minutes" :min="1" :max="240" />
        </el-form-item>

        <el-divider content-position="left">派发联系人</el-divider>
        <div class="dispatch-list">
          <div v-for="(contact, index) in config.alarm_contacts" :key="contact.id || index" class="dispatch-card">
            <div class="dispatch-card__grid">
              <el-input v-model="contact.name" placeholder="姓名" />
              <el-input v-model="contact.id" placeholder="ID" />
              <el-input v-model="contact.role" placeholder="角色" />
              <el-switch v-model="contact.enabled" />
              <el-input v-model="contact.webhook_url" placeholder="Webhook 地址" />
              <el-input v-model="contact.wechat_openid" placeholder="预留微信 OpenID" />
            </div>
            <div class="dispatch-card__actions">
              <el-button type="danger" text @click="removeAlarmContact(index)">移除</el-button>
            </div>
          </div>
        </div>
        <el-form-item>
          <el-button @click="addAlarmContact">添加联系人</el-button>
        </el-form-item>

        <el-divider content-position="left">派发规则</el-divider>
        <div class="dispatch-list">
          <div v-for="(rule, index) in config.alarm_dispatch_rules" :key="rule.id || index" class="dispatch-card">
            <div class="dispatch-card__grid dispatch-card__grid--rule">
              <el-input v-model="rule.name" placeholder="规则名称" />
              <el-input v-model="rule.id" placeholder="规则 ID" />
              <el-input v-model="rule.alarm_type" placeholder="报警类型（可选）" />
              <el-input v-model="rule.room" placeholder="机房（可选）" />
              <el-input v-model="rule.source_type" placeholder="来源类型（可选）" />
              <el-input v-model="rule.priority" placeholder="优先级" />
              <el-input-number v-model="rule.due_minutes" :min="1" :max="240" />
              <el-switch v-model="rule.enabled" />
              <el-select v-model="rule.contact_ids" multiple filterable class="dispatch-card__contact-select" placeholder="目标联系人">
                <el-option
                  v-for="contact in availableAlarmContacts"
                  :key="contact.id"
                  :label="`${contact.name || contact.id} (${contact.id})`"
                  :value="contact.id"
                />
              </el-select>
            </div>
            <div class="dispatch-card__actions">
              <el-button type="danger" text @click="removeDispatchRule(index)">移除</el-button>
            </div>
          </div>
        </div>
        <el-form-item>
          <el-button @click="addDispatchRule">添加规则</el-button>
        </el-form-item>

        <el-divider content-position="left">微信（预留）</el-divider>
        <div class="dispatch-help">
          当前现场交付仍使用联系人 Webhook 地址；以下字段预留给后续公众号切换。
        </div>
        <el-form-item label="启用微信">
          <el-switch v-model="config.wechat_enabled" />
        </el-form-item>
        <el-form-item label="应用 ID">
          <el-input v-model="config.wechat_app_id" placeholder="预留" />
        </el-form-item>
        <el-form-item label="应用密钥">
          <el-input v-model="config.wechat_app_secret" placeholder="预留" show-password />
        </el-form-item>
        <el-form-item label="模板 ID">
          <el-input v-model="config.wechat_template_id" placeholder="预留" />
        </el-form-item>
        <el-form-item label="小程序 AppID">
          <el-input v-model="config.wechat_miniprogram_appid" placeholder="预留" />
        </el-form-item>

        <el-divider content-position="left">语音配置</el-divider>
        <el-form-item label="声音异常自动恢复">
          <el-switch v-model="config.audio_monitoring_autostart" />
          <span class="dispatch-help">服务重启后自动恢复已启用且基线就绪的声音点位；没有基线的点位不会启动。</span>
        </el-form-item>
        <el-form-item label="声音监测间隔(秒)">
          <el-input-number v-model="config.audio_monitoring_interval_seconds" :min="1" :max="300" />
        </el-form-item>
        <el-form-item label="启用 TTS">
          <el-switch v-model="config.tts_enabled" />
        </el-form-item>
        <el-form-item label="音量">
          <el-slider v-model="config.voice_volume" :min="0" :max="1" :step="0.1" />
        </el-form-item>
        <el-form-item label="语音运行态">
          <el-alert
            :title="voiceStatusSummary.text"
            :type="voiceStatusSummary.type"
            :closable="false"
            show-icon
            class="voice-status-alert"
          />
          <div class="voice-status-grid">
            <span>播放目标：{{ voiceStatusSummary.targetText }}</span>
            <span>摄像机下发：{{ voiceStatusSummary.cameraDeliverySupported ? '支持' : '不支持' }}</span>
            <span>TTS 引擎：{{ voiceStatusSummary.engineAvailable ? '可用' : '不可用' }}</span>
            <span>队列积压：{{ voiceStatusSummary.queueSize }}</span>
            <span>最近请求：{{ formatTime(voiceStatusSummary.lastRequestedAt) }}</span>
            <span>最近完成：{{ formatTime(voiceStatusSummary.lastCompletedAt) }}</span>
          </div>
          <div v-if="voiceStatusSummary.lastError" class="voice-status-error">
            最近错误：{{ voiceStatusSummary.lastError }}
          </div>
        </el-form-item>
        <el-form-item>
          <el-button @click="testVoice">测试语音</el-button>
          <el-button @click="loadVoiceStatus">刷新语音状态</el-button>
        </el-form-item>

        <el-divider content-position="left">运维巡检</el-divider>
        <el-form-item label="摄像头离线阈值(秒)">
          <el-input-number v-model="config.camera_offline_after_seconds" :min="5" :max="3600" />
        </el-form-item>
        <el-form-item label="传感器离线阈值(秒)">
          <el-input-number v-model="config.sensor_offline_after_seconds" :min="5" :max="86400" />
        </el-form-item>
        <el-form-item label="传感器告警确认次数">
          <el-input-number v-model="config.sensor_confirmation_samples" :min="1" :max="20" />
        </el-form-item>
        <el-form-item label="传感器恢复确认次数">
          <el-input-number v-model="config.sensor_recovery_samples" :min="1" :max="20" />
        </el-form-item>
        <el-form-item label="传感器恢复滞回">
          <el-input-number v-model="config.sensor_hysteresis" :min="0" :max="100000" :step="0.1" :precision="2" />
        </el-form-item>
        <el-form-item label="传感器最大变化率/分钟">
          <el-input-number v-model="config.sensor_max_change_per_minute" :min="0" :max="100000" :step="0.1" :precision="2" />
        </el-form-item>
        <el-form-item label="传感器最大历史偏差(秒)">
          <el-input-number v-model="config.sensor_max_past_skew_seconds" :min="0" :max="86400" />
        </el-form-item>
        <el-form-item label="传感器最大未来偏差(秒)">
          <el-input-number v-model="config.sensor_max_future_skew_seconds" :min="0" :max="86400" />
        </el-form-item>
        <el-form-item label="多源关联">
          <el-switch v-model="config.alarm_correlation_enabled" />
        </el-form-item>
        <el-form-item label="多源关联窗口(秒)">
          <el-input-number v-model="config.alarm_correlation_window_seconds" :min="10" :max="3600" />
        </el-form-item>
        <el-form-item label="多源最少来源数">
          <el-input-number v-model="config.alarm_correlation_min_sources" :min="2" :max="3" />
        </el-form-item>
        <el-form-item label="关联要求同一风险类别">
          <el-switch v-model="config.alarm_correlation_require_category_match" />
        </el-form-item>
        <el-form-item label="误报建议最少复核数">
          <el-input-number v-model="config.alarm_false_positive_recommendation_min_reviews" :min="1" :max="100" />
        </el-form-item>
        <el-form-item label="误报建议触发比例">
          <el-input-number v-model="config.alarm_false_positive_recommendation_rate" :min="0" :max="1" :step="0.05" :precision="2" />
        </el-form-item>
        <el-form-item label="误报建议统计天数">
          <el-input-number v-model="config.alarm_false_positive_recommendation_window_days" :min="1" :max="365" />
        </el-form-item>
        <el-form-item label="网关离线阈值(秒)">
          <el-input-number v-model="config.gateway_offline_after_seconds" :min="5" :max="86400" />
        </el-form-item>
        <el-form-item label="网关轮询周期(秒)">
          <el-input-number v-model="config.gateway_poll_interval_seconds" :min="1" :max="300" />
        </el-form-item>
        <el-form-item label="磁盘预警阈值(GB)">
          <el-input-number v-model="config.disk_free_warning_gb" :min="1" :max="1024" :step="1" />
        </el-form-item>
        <el-form-item label="巡检周期(秒)">
          <el-input-number v-model="config.operations_check_interval_seconds" :min="5" :max="300" />
        </el-form-item>
        <el-form-item label="诊断保留份数">
          <el-input-number v-model="config.diagnostics_retention_count" :min="1" :max="200" />
        </el-form-item>
        <el-form-item label="诊断保留天数">
          <el-input-number v-model="config.diagnostics_retention_days" :min="1" :max="365" />
        </el-form-item>
        <el-form-item label="积水报告保留份数">
          <el-input-number v-model="config.water_acceptance_report_retention_count" :min="0" :max="200" />
        </el-form-item>

        <el-divider content-position="left">值守大屏规则</el-divider>
        <el-form-item label="每页画面数">
          <el-input-number v-model="config.watchboard_page_size" :min="1" :max="9" />
        </el-form-item>
        <el-form-item label="轮播秒数">
          <el-input-number v-model="config.watchboard_rotation_seconds" :min="3" :max="60" />
        </el-form-item>
        <el-form-item label="优先模式">
          <el-select v-model="config.watchboard_priority_mode">
            <el-option label="风险优先" value="risk_first" />
            <el-option label="分析中优先" value="analyzing_first" />
            <el-option label="全部轮播" value="all" />
          </el-select>
        </el-form-item>
        <el-form-item label="分组方式">
          <el-select v-model="config.watchboard_group_mode">
            <el-option label="不分组" value="all" />
            <el-option label="按机房分组" value="room" />
            <el-option label="按状态分组" value="status" />
          </el-select>
        </el-form-item>
        <el-form-item label="设备过滤">
          <el-select v-model="config.watchboard_filter_mode">
            <el-option label="全部设备" value="all" />
            <el-option label="仅风险设备" value="risk_only" />
            <el-option label="仅分析中设备" value="analyzing_only" />
          </el-select>
        </el-form-item>
        <el-form-item label="默认机房">
          <el-input v-model="config.watchboard_saved_room" placeholder="留空表示全部机房" />
        </el-form-item>

        <el-divider content-position="left">日志配置</el-divider>
        <el-form-item label="日志级别">
          <el-select v-model="config.log_level">
            <el-option label="DEBUG" value="DEBUG" />
            <el-option label="INFO" value="INFO" />
            <el-option label="WARNING" value="WARNING" />
            <el-option label="ERROR" value="ERROR" />
          </el-select>
        </el-form-item>
        <el-form-item label="日志路径">
          <el-input v-model="config.log_path" placeholder="./logs" />
        </el-form-item>
        <el-form-item label="结构化日志">
          <el-switch v-model="config.structured_logging_enabled" />
        </el-form-item>

        <el-divider content-position="left">备注模板</el-divider>
        <div class="note-template-list">
          <div v-for="(item, index) in noteTemplates" :key="item.key || index" class="note-template-item">
            <el-input v-model="item.label" placeholder="模板名称" />
            <el-input v-model="item.key" placeholder="模板标识" />
            <el-input v-model="item.category" placeholder="模板分类" />
            <el-input v-model="item.note" type="textarea" :rows="2" placeholder="模板内容" />
          </div>
        </div>
        <el-form-item>
          <el-button @click="noteTemplates.push({ key: '', label: '', category: '', note: '' })">添加模板</el-button>
        </el-form-item>

        <el-divider content-position="left">诊断包历史</el-divider>
        <div class="diagnostics-filters">
          <el-select v-model="diagnosticsFilters.redaction" clearable placeholder="脱敏级别">
            <el-option label="全部级别" value="" />
            <el-option label="标准脱敏" value="standard" />
            <el-option label="严格脱敏" value="strict" />
            <el-option label="不脱敏" value="none" />
          </el-select>
          <el-date-picker
            v-model="diagnosticsDateRange"
            type="datetimerange"
            range-separator="至"
            start-placeholder="开始时间"
            end-placeholder="结束时间"
            value-format="YYYY-MM-DDTHH:mm:ssXXX"
          />
          <el-button @click="loadDiagnosticsHistory">查询</el-button>
          <el-button @click="resetDiagnosticsFilters">重置</el-button>
        </div>

        <div class="diagnostics-history">
          <div v-for="item in diagnosticsHistory" :key="item.name" class="diagnostics-item">
            <div>
              <div class="diagnostics-item__name">{{ item.name }}</div>
              <div class="diagnostics-item__meta">{{ formatTime(item.created_at) }} / 脱敏 {{ item.redaction }} / {{ item.size_bytes }} 字节</div>
            </div>
            <div class="diagnostics-item__actions">
              <el-button size="small" @click="window.open(systemApi.getDiagnosticsHistoryDownloadUrl(item.name), '_blank')">下载</el-button>
              <el-button size="small" type="danger" @click="deleteDiagnostics(item.name)">删除</el-button>
            </div>
          </div>
          <div v-if="diagnosticsHistory.length === 0" class="diagnostics-empty">暂无匹配的诊断包</div>
        </div>
        <el-pagination
          class="diagnostics-pagination"
          layout="prev, pager, next, total"
          :total="diagnosticsTotal"
          :page-size="diagnosticsPageSize"
          :current-page="diagnosticsPage"
          @current-change="handleDiagnosticsPageChange"
        />

        <div class="diagnostics-cleanup-status">
          上次清理：{{ formatTime(cleanupStatus.ran_at) }} / 删除 {{ cleanupStatus.deleted }} 个 / 剩余 {{ cleanupStatus.remaining }} 个
        </div>

        <el-form-item>
          <el-select v-model="diagnosticsRedaction" class="diagnostics-redaction">
            <el-option label="标准脱敏" value="standard" />
            <el-option label="严格脱敏" value="strict" />
            <el-option label="不脱敏" value="none" />
          </el-select>
          <el-button type="primary" @click="saveConfig">保存配置</el-button>
          <el-button @click="loadConfig">重载</el-button>
          <el-button :loading="operationsStore.exporting" @click="exportDiagnostics">导出诊断包</el-button>
          <el-button @click="cleanupDiagnostics">立即清理诊断历史</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDatePicker,
  ElDivider,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElPagination,
  ElSelect,
  ElSlider,
  ElSwitch,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { alarmApi, annotationApi, systemApi, voiceApi } from '@/api'
import { useOperationsStore } from '@/stores/operations'
import {
  buildAlarmDispatchConfigPatch,
  createEmptyAlarmContact,
  createEmptyDispatchRule,
  validateAlarmDispatchConfig
} from '@/utils/alarmDispatchConfig'
import {
  buildDatasetExportRequest,
  buildVisualModelActivationConfigPatch,
  formatModelMetricSummary,
  formatVisualModelRegistryEntries,
  getVisualModelStageText,
  hasRollbackCandidate
} from '@/utils/modelRegistry'
import { summarizeVoiceStatus } from '@/utils/voiceStatus'

const loading = ref(false)
const operationsStore = useOperationsStore()
const noteTemplates = ref([])
const diagnosticsHistory = ref([])
const diagnosticsRedaction = ref('standard')
const diagnosticsFilters = ref({
  redaction: '',
  date_from: '',
  date_to: ''
})
const diagnosticsDateRange = ref([])
const diagnosticsPage = ref(1)
const diagnosticsPageSize = ref(8)
const diagnosticsTotal = ref(0)
const cleanupStatus = ref({
  ran_at: null,
  deleted: 0,
  remaining: 0
})
const visualModelRegistry = ref({ active_model: '', models: {} })
const annotationProjects = ref([])
const selectedAnnotationProjectId = ref('')
const latestDatasetExportPath = ref('')
const datasetExporting = ref(false)
const voiceStatus = ref({})
const visualModelReleaseRecords = ref([])
const databaseMigrationPlan = ref({ backend: '', tables: {} })
const migrationPlanLoading = ref(false)
const gatewayProtocolValidation = ref({})
const gatewayProtocolValidationLoading = ref(false)
const externalRoiReplayReport = ref({})
const externalRoiReplayLoading = ref(false)
const visualModelEntries = computed(() => formatVisualModelRegistryEntries(visualModelRegistry.value))
const activeVisualModelEntry = computed(() => visualModelEntries.value.find(item => item.isActive))
const activeVisualModelStageText = computed(() => getVisualModelStageText(config.value.visual_model_stage || activeVisualModelEntry.value?.stage))
const activeVisualModelMetricSummary = computed(() => formatModelMetricSummary(activeVisualModelEntry.value?.metrics || {}))
const canRollbackVisualModel = computed(() => hasRollbackCandidate(visualModelRegistry.value))
const availableAlarmContacts = computed(() => (config.value.alarm_contacts || []).filter(item => item?.id))
const voiceStatusSummary = computed(() => summarizeVoiceStatus(voiceStatus.value))
const migrationPlanTableRows = computed(() => Object.entries(databaseMigrationPlan.value.tables || {})
  .map(([name, table]) => ({
    name,
    columnCount: Array.isArray(table.columns) ? table.columns.length : 0,
    limitOffsetClause: table.limit_offset_clause || '-',
    upsertSql: table.upsert_sql || '-'
  }))
  .sort((left, right) => left.name.localeCompare(right.name)))

const config = ref({
  host: '0.0.0.0',
  port: 8000,
  debug: false,
  monitoring_only: true,
  database_backend: 'sqlite',
  database_url: '',
  db_path: './data/monitor.db',
  model_path: './assets/models/yolov8n.pt',
  fire_smoke_model_path: '',
  visual_model_name: '',
  visual_model_path: '',
  visual_model_stage: '',
  visual_model_labels: [],
  visual_model_metrics_path: '',
  use_gpu: false,
  analyze_interval: 5.0,
  enable_voice: false,
  enable_push: false,
  alarm_cooldown: 60,
  alarm_ack_timeout_minutes: 30,
  tts_enabled: false,
  voice_volume: 0.8,
  audio_monitoring_autostart: false,
  audio_monitoring_interval_seconds: 5,
  audio_monitoring_sample_seconds: 1,
  push_webhook: '',
  alarm_snapshot_dir: './data/alarm_snapshots',
  alarm_contacts: [],
  alarm_dispatch_rules: [],
  wechat_enabled: false,
  wechat_app_id: '',
  wechat_app_secret: '',
  wechat_template_id: '',
  wechat_miniprogram_appid: '',
  camera_offline_after_seconds: 30,
  sensor_offline_after_seconds: 300,
  sensor_confirmation_samples: 1,
  sensor_recovery_samples: 1,
  sensor_hysteresis: 0,
  sensor_max_change_per_minute: 0,
  sensor_max_past_skew_seconds: 300,
  sensor_max_future_skew_seconds: 60,
  alarm_correlation_enabled: true,
  alarm_correlation_window_seconds: 120,
  alarm_correlation_min_sources: 2,
  alarm_correlation_require_category_match: true,
  alarm_false_positive_recommendation_min_reviews: 3,
  alarm_false_positive_recommendation_rate: 0.5,
  alarm_false_positive_recommendation_window_days: 30,
  gateway_offline_after_seconds: 300,
  gateway_poll_interval_seconds: 30,
  disk_free_warning_gb: 5,
  operations_check_interval_seconds: 30,
  diagnostics_retention_count: 20,
  diagnostics_retention_days: 30,
  water_acceptance_report_retention_count: 20,
  watchboard_page_size: 4,
  watchboard_rotation_seconds: 8,
  watchboard_priority_mode: 'risk_first',
  watchboard_group_mode: 'all',
  watchboard_filter_mode: 'all',
  watchboard_saved_room: '',
  log_level: 'INFO',
  log_path: './logs',
  structured_logging_enabled: false
})

async function loadDiagnosticsHistory() {
  if (diagnosticsDateRange.value?.length === 2) {
    diagnosticsFilters.value.date_from = diagnosticsDateRange.value[0]
    diagnosticsFilters.value.date_to = diagnosticsDateRange.value[1]
  } else {
    diagnosticsFilters.value.date_from = ''
    diagnosticsFilters.value.date_to = ''
  }
  const payload = await systemApi.getDiagnosticsHistory({
    redaction: diagnosticsFilters.value.redaction || undefined,
    date_from: diagnosticsFilters.value.date_from || undefined,
    date_to: diagnosticsFilters.value.date_to || undefined,
    page: diagnosticsPage.value,
    page_size: diagnosticsPageSize.value
  })
  diagnosticsHistory.value = payload.items || []
  diagnosticsTotal.value = payload.total || 0
  diagnosticsPage.value = payload.page || 1
  diagnosticsPageSize.value = payload.page_size || diagnosticsPageSize.value
}

async function loadVisualModelReleaseRecords() {
  const payload = await systemApi.getVisualModelReleaseRecords({ limit: 20 })
  visualModelReleaseRecords.value = payload.items || []
}

async function loadConfig() {
  loading.value = true
  try {
    const [
      data,
      templatePayload,
      cleanupPayload,
      visualModelsPayload,
      visualModelReleasePayload,
      annotationProjectsPayload,
      voiceStatusPayload
    ] = await Promise.all([
      systemApi.getConfig(),
      alarmApi.getNoteTemplates(),
      systemApi.getDiagnosticsCleanupStatus(),
      systemApi.getVisualModels(),
      systemApi.getVisualModelReleaseRecords({ limit: 20 }),
      annotationApi.getProjects(),
      voiceApi.status()
    ])
    const alarmDispatchPatch = buildAlarmDispatchConfigPatch(data || {})
    config.value = {
      ...config.value,
      ...data,
      ...alarmDispatchPatch
    }
    noteTemplates.value = templatePayload.items || []
    cleanupStatus.value = cleanupPayload || cleanupStatus.value
    visualModelRegistry.value = visualModelsPayload || visualModelRegistry.value
    visualModelReleaseRecords.value = visualModelReleasePayload.items || []
    annotationProjects.value = annotationProjectsPayload || []
    voiceStatus.value = voiceStatusPayload || {}
    await loadDiagnosticsHistory()
  } catch {
    ElMessage.error('加载配置失败')
  } finally {
    loading.value = false
  }
}

async function saveConfig() {
  try {
    const alarmDispatchPatch = buildAlarmDispatchConfigPatch(config.value)
    validateAlarmDispatchConfig(alarmDispatchPatch)
    const nextConfig = {
      ...config.value,
      ...alarmDispatchPatch
    }
    loading.value = true
    const [savedConfig] = await Promise.all([
      systemApi.updateConfig(nextConfig),
      alarmApi.updateNoteTemplates(noteTemplates.value)
    ])
    config.value = {
      ...config.value,
      ...savedConfig,
      ...buildAlarmDispatchConfigPatch(savedConfig)
    }
    ElMessage.success('配置保存成功')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '保存配置失败')
  } finally {
    loading.value = false
  }
}

async function loadDatabaseMigrationPlan() {
  migrationPlanLoading.value = true
  try {
    databaseMigrationPlan.value = await systemApi.getDatabaseMigrationPlan('postgresql')
    ElMessage.success('PostgreSQL 迁移计划已加载')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '加载数据库迁移计划失败')
  } finally {
    migrationPlanLoading.value = false
  }
}

async function loadGatewayProtocolValidation() {
  gatewayProtocolValidationLoading.value = true
  try {
    gatewayProtocolValidation.value = await systemApi.validateGatewayProtocols()
    if (gatewayProtocolValidation.value.ok) {
      ElMessage.success('协议插件包校验通过')
    } else {
      ElMessage.warning('协议插件包校验未通过或未配置')
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '校验协议插件包失败')
  } finally {
    gatewayProtocolValidationLoading.value = false
  }
}

function downloadGatewayProtocolValidation() {
  window.open(systemApi.getGatewayProtocolValidationDownloadUrl(), '_blank')
}

async function generateExternalRoiReplayReport() {
  externalRoiReplayLoading.value = true
  try {
    externalRoiReplayReport.value = await systemApi.createExternalRoiReplayReport({
      include_local: true,
      per_sample: true
    })
    if (externalRoiReplayReport.value.ok) {
      ElMessage.success('外部 ROI 批量对比报告已生成')
    } else {
      ElMessage.warning('外部 ROI 批量对比报告存在失败项')
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '生成外部 ROI 批量对比报告失败')
  } finally {
    externalRoiReplayLoading.value = false
  }
}

function downloadExternalRoiReplayReport() {
  window.open(systemApi.getExternalRoiReplayReportDownloadUrl(), '_blank')
}

async function testVoice() {
  try {
    const payload = await voiceApi.test()
    voiceStatus.value = payload || {}
    const message = payload.target === 'host_tts'
      ? '已触发本机 TTS 播放测试，当前不包含摄像机外放。'
      : (payload.message || '语音测试已触发')
    ElMessage.success(message)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '语音测试失败')
  }
}

async function loadVoiceStatus() {
  try {
    voiceStatus.value = await voiceApi.status()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '加载语音状态失败')
  }
}

async function exportDiagnostics() {
  try {
    window.open(`${systemApi.getDiagnosticsDownloadUrl()}?redaction=${encodeURIComponent(diagnosticsRedaction.value)}`, '_blank')
    ElMessage.success('已开始下载诊断包')
    window.setTimeout(loadConfig, 1000)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '导出诊断包失败')
  }
}

async function activateVisualModel(entry, stage) {
  try {
    const response = await systemApi.activateVisualModel(entry.modelName, stage)
    config.value = {
      ...config.value,
      ...buildVisualModelActivationConfigPatch({ ...entry, stage }, response.config || config.value)
    }
    visualModelRegistry.value = await systemApi.getVisualModels()
    await loadVisualModelReleaseRecords()
    ElMessage.success(`视觉模型已激活：${entry.modelName}`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '激活视觉模型失败')
  }
}

async function rollbackVisualModel() {
  try {
    const response = await systemApi.rollbackVisualModel()
    config.value = {
      ...config.value,
      ...(response.config || {})
    }
    visualModelRegistry.value = await systemApi.getVisualModels()
    await loadVisualModelReleaseRecords()
    ElMessage.success(`已回滚到模型：${response.active_model}`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '模型回滚失败')
  }
}

async function exportAnnotationDataset() {
  try {
    datasetExporting.value = true
    const payload = buildDatasetExportRequest(selectedAnnotationProjectId.value)
    const result = await annotationApi.exportProject(payload.project_id)
    latestDatasetExportPath.value = result.data_yaml || result.dataset_root || ''
    ElMessage.success('数据集导出完成')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '导出训练数据集失败')
  } finally {
    datasetExporting.value = false
  }
}

async function cleanupDiagnostics() {
  try {
    const result = await systemApi.cleanupDiagnostics()
    ElMessage.success(`已清理 ${result.deleted} 个诊断包，剩余 ${result.remaining} 个`)
    await loadConfig()
  } catch {
    ElMessage.error('清理诊断包失败')
  }
}

async function deleteDiagnostics(name) {
  try {
    await systemApi.deleteDiagnosticsHistory(name)
    ElMessage.success('诊断包已删除')
    await loadDiagnosticsHistory()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除诊断包失败')
  }
}

function handleDiagnosticsPageChange(page) {
  diagnosticsPage.value = page
  loadDiagnosticsHistory()
}

function resetDiagnosticsFilters() {
  diagnosticsFilters.value = { redaction: '', date_from: '', date_to: '' }
  diagnosticsDateRange.value = []
  diagnosticsPage.value = 1
  loadDiagnosticsHistory()
}

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN')
}

function addAlarmContact() {
  config.value.alarm_contacts.push(createEmptyAlarmContact())
}

function removeAlarmContact(index) {
  config.value.alarm_contacts.splice(index, 1)
}

function addDispatchRule() {
  config.value.alarm_dispatch_rules.push(createEmptyDispatchRule())
}

function removeDispatchRule(index) {
  config.value.alarm_dispatch_rules.splice(index, 1)
}

onMounted(() => {
  loadConfig()
})
</script>

<style scoped lang="scss">
.note-template-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 12px;
}

.note-template-item {
  display: grid;
  grid-template-columns: 140px 140px 120px 1fr;
  gap: 10px;
}

.visual-model-list {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.visual-model-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
}

.visual-model-tags,
.visual-model-item__title,
.visual-model-item__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.visual-model-item__body {
  min-width: 0;
  flex: 1;
}

.visual-model-item__actions {
  justify-content: flex-end;
  flex-shrink: 0;
}

.visual-model-item__name {
  font-weight: 600;
  color: #0f172a;
}

.visual-model-item__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #64748b;
}

.visual-model-item__meta--warning {
  color: #b45309;
}

.migration-plan {
  width: 100%;
  margin-top: 8px;
}

.migration-plan__summary {
  margin-left: 10px;
  font-size: 12px;
  color: #64748b;
}

.gateway-plugin-validation {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 8px 0 16px;
}

.gateway-plugin-validation__meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #64748b;
}

.gateway-plugin-validation__error {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fff7ed;
  color: #b45309;
  font-size: 12px;
}

.dispatch-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 12px;
}

.dispatch-card {
  padding: 12px;
  border-radius: 12px;
  background: #f8fafc;
}

.dispatch-card__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  align-items: center;
}

.dispatch-card__grid--rule {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.dispatch-card__contact-select {
  grid-column: 1 / -1;
}

.dispatch-card__actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 8px;
}

.dispatch-help {
  margin-bottom: 12px;
  padding: 12px;
  border-radius: 10px;
  background: #eff6ff;
  color: #1d4ed8;
}

.voice-status-alert {
  width: 100%;
  margin-bottom: 10px;
}

.voice-status-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 16px;
  width: 100%;
  font-size: 12px;
  color: #475569;
}

.voice-status-error {
  width: 100%;
  margin-top: 8px;
  font-size: 12px;
  color: #b45309;
}

.diagnostics-filters {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.diagnostics-history {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 12px;
}

.diagnostics-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
}

.diagnostics-item__actions {
  display: flex;
  gap: 8px;
}

.diagnostics-redaction {
  width: 140px;
}

.diagnostics-item__name {
  font-weight: 600;
  color: #0f172a;
}

.diagnostics-item__meta,
.diagnostics-empty {
  margin-top: 4px;
  font-size: 12px;
  color: #64748b;
}

.diagnostics-pagination {
  margin-bottom: 12px;
}

.diagnostics-cleanup-status {
  margin-bottom: 12px;
  font-size: 12px;
  color: #64748b;
}

@media (max-width: 900px) {
  .note-template-item {
    grid-template-columns: 1fr;
  }

  .dispatch-card__grid,
  .dispatch-card__grid--rule,
  .voice-status-grid {
    grid-template-columns: 1fr;
  }

  .visual-model-item {
    align-items: stretch;
    flex-direction: column;
  }

  .visual-model-item__actions {
    justify-content: flex-start;
  }
}
</style>
