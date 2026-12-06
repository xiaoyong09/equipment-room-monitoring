<template>
  <section class="digital-meter-fields">
    <strong>数字仪表显示区</strong>
    <p v-if="roi.field_text_only">该点位配置为文字显示，仅作辅助信息，不参与数值越限和读数精度核对。</p>
    <template v-if="fields.length">
      <p>数值报警和逐点读数核对只针对主读数；主区不可读时不会改用其他显示区。各区范围相对于整个仪表 ROI，区内显示窗参数再作用于该区，整表显示窗不重复裁剪各区。需要分别报警时请为各数值建立独立仪表点位。</p>
      <label>数值主读数
        <el-select :model-value="primaryIndex" aria-label="数字仪表数值主读数" @update:model-value="selectPrimary">
          <el-option v-for="(field, index) in fields" :key="index" :value="index" :label="digitalDisplayName(field, index)" :disabled="Boolean(field.field_text_only)" />
        </el-select>
      </label>
      <p v-for="(field, index) in fields" :key="index">{{ digitalDisplayName(field, index) }} · {{ field.field_text_only ? '文字辅助' : '数值' }} · {{ field.ocr_backend || roi.ocr_backend }} · X {{ field.x ?? 0 }} / Y {{ field.y ?? 0 }} / 宽 {{ field.width ?? 1 }} / 高 {{ field.height ?? 1 }}</p>
      <p>显示区划分沿用已有或导入模板，保存 ROI 会保留各区参数；切换主读数时须核对单位、量程及报警阈值，保存后重新采样核对。</p>
    </template>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { ElSelect, ElOption } from 'element-plus'
import { digitalDisplayName } from '@/utils/digitalMeterFields'

const props = defineProps({ roi: { type: Object, required: true } })
const emit = defineEmits(['change-fields'])
const fields = computed(() => props.roi.sub_displays || [])
const primaryIndex = computed(() => {
  const explicit = fields.value.findIndex(field => field.is_primary)
  return explicit >= 0 ? explicit : fields.value.findIndex(field => !field.field_text_only)
})
function selectPrimary(index) {
  emit('change-fields', fields.value.map((field, current) => ({ ...field, is_primary: current === index })))
}
</script>

<style scoped>
.digital-meter-fields { border: 1px solid var(--el-border-color); border-radius: 6px; padding: 12px; min-width: 0; }
.digital-meter-fields p { font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; margin: 6px 0; }
.digital-meter-fields .el-select { width: 100%; margin-top: 6px; }
</style>
