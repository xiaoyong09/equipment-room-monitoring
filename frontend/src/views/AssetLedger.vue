<template>
  <div class="page-container asset-ledger">
    <div class="page-header asset-ledger__header">
      <div>
        <h2 class="page-title">资产台账</h2>
        <div class="asset-ledger__subtitle">站点、机房、设备资产和绑定关系管理</div>
      </div>
      <div class="asset-ledger__actions">
        <el-button @click="loadAll">刷新</el-button>
        <el-button type="primary" @click="openAssetDialog()">
          <el-icon><Plus /></el-icon>
          新增资产
        </el-button>
      </div>
    </div>

    <div class="asset-ledger__stats" v-loading="loading">
      <div v-for="row in summaryRows" :key="row.key" class="asset-ledger__stat">
        <div class="asset-ledger__stat-label">{{ row.label }}</div>
        <div class="asset-ledger__stat-value">{{ row.value }}</div>
      </div>
    </div>

    <div class="asset-ledger__layout">
      <div class="chart-container asset-ledger__tree">
        <div class="chart-title">资产层级</div>
        <el-tree
          :data="assetTree"
          node-key="id"
          default-expand-all
          empty-text="暂无资产层级"
          :props="{ label: 'label', children: 'children' }"
        />
      </div>

      <div class="table-container asset-ledger__main">
        <el-tabs v-model="activeTab">
          <el-tab-pane label="站点" name="sites">
            <div class="asset-ledger__toolbar">
              <span>共 {{ sites.length }} 个站点</span>
              <el-button type="primary" @click="openSiteDialog()">新增站点</el-button>
            </div>
            <el-table :data="sites" v-loading="loading">
              <el-table-column label="站点名称" min-width="160">
                <template #default="{ row }">{{ displaySiteName(row) }}</template>
              </el-table-column>
              <el-table-column prop="code" label="编码" width="120" />
              <el-table-column label="位置" min-width="160">
                <template #default="{ row }">{{ getDisplayLocationName(row.location) }}</template>
              </el-table-column>
              <el-table-column prop="description" label="说明" min-width="200" />
              <el-table-column label="操作" width="160" fixed="right">
                <template #default="{ row }">
                  <el-button size="small" @click="openSiteDialog(row)">编辑</el-button>
                  <el-popconfirm title="删除站点会级联删除下属机房和资产，确定继续？" @confirm="deleteSite(row.id)">
                    <template #reference>
                      <el-button size="small" type="danger">删除</el-button>
                    </template>
                  </el-popconfirm>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="机房" name="rooms">
            <div class="asset-ledger__toolbar">
              <span>共 {{ rooms.length }} 个机房</span>
              <el-button type="primary" :disabled="sites.length === 0" @click="openRoomDialog()">新增机房</el-button>
            </div>
            <el-table :data="rooms" v-loading="loading">
              <el-table-column label="机房名称" min-width="150">
                <template #default="{ row }">{{ displayRoomName(row) }}</template>
              </el-table-column>
              <el-table-column label="所属站点" min-width="160">
                <template #default="{ row }">{{ siteName(row.site_id) }}</template>
              </el-table-column>
              <el-table-column prop="floor_name" label="楼层" width="120" />
              <el-table-column prop="room_type" label="类型" width="140" />
              <el-table-column label="位置" min-width="160">
                <template #default="{ row }">{{ getDisplayLocationName(row.location) }}</template>
              </el-table-column>
              <el-table-column label="操作" width="160" fixed="right">
                <template #default="{ row }">
                  <el-button size="small" @click="openRoomDialog(row)">编辑</el-button>
                  <el-popconfirm title="删除机房会级联删除下属资产，确定继续？" @confirm="deleteRoom(row.id)">
                    <template #reference>
                      <el-button size="small" type="danger">删除</el-button>
                    </template>
                  </el-popconfirm>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="资产" name="assets">
            <div class="asset-ledger__toolbar asset-ledger__toolbar--wrap">
              <div class="asset-ledger__filters">
                <el-select v-model="filters.siteId" clearable placeholder="按站点筛选" @change="handleFilterChange">
                  <el-option v-for="site in sites" :key="site.id" :label="displaySiteName(site)" :value="site.id" />
                </el-select>
                <el-select v-model="filters.roomId" clearable placeholder="按机房筛选" @change="loadAssetRecords">
                  <el-option v-for="room in filteredRooms" :key="room.id" :label="roomLabel(room)" :value="room.id" />
                </el-select>
              </div>
              <el-button type="primary" @click="openAssetDialog()">新增资产</el-button>
            </div>
            <el-table :data="assetRecords" v-loading="loading">
              <el-table-column label="资产名称" min-width="170">
                <template #default="{ row }">{{ getDisplayLabel(row.name, '未命名资产') }}</template>
              </el-table-column>
              <el-table-column prop="asset_type" label="类型" width="120" />
              <el-table-column label="站点 / 机房" min-width="220">
                <template #default="{ row }">{{ siteName(row.site_id) }} / {{ roomName(row.room_id) }}</template>
              </el-table-column>
              <el-table-column label="绑定对象" min-width="180">
                <template #default="{ row }">
                  {{ row.device_ref_type || '-' }} {{ row.device_ref_id || '' }}
                </template>
              </el-table-column>
              <el-table-column prop="status" label="状态" width="110">
                <template #default="{ row }">
                  <el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status || 'active' }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="160" fixed="right">
                <template #default="{ row }">
                  <el-button size="small" @click="openAssetDialog(row)">编辑</el-button>
                  <el-popconfirm title="确定删除该资产？" @confirm="deleteAsset(row.id)">
                    <template #reference>
                      <el-button size="small" type="danger">删除</el-button>
                    </template>
                  </el-popconfirm>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>

    <el-dialog v-model="siteDialogVisible" :title="editingSiteId ? '编辑站点' : '新增站点'" width="520px">
      <el-form :model="siteForm" label-width="90px">
        <el-form-item label="站点名称" required>
          <el-input v-model="siteForm.name" />
        </el-form-item>
        <el-form-item label="编码">
          <el-input v-model="siteForm.code" />
        </el-form-item>
        <el-form-item label="位置">
          <el-input v-model="siteForm.location" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="siteForm.description" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="siteDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitSite">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="roomDialogVisible" :title="editingRoomId ? '编辑机房' : '新增机房'" width="560px">
      <el-form :model="roomForm" label-width="90px">
        <el-form-item label="所属站点" required>
          <el-select v-model="roomForm.site_id" filterable placeholder="选择站点">
            <el-option v-for="site in sites" :key="site.id" :label="displaySiteName(site)" :value="site.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="机房名称" required>
          <el-input v-model="roomForm.name" />
        </el-form-item>
        <el-form-item label="楼层">
          <el-input v-model="roomForm.floor_name" />
        </el-form-item>
        <el-form-item label="类型">
          <el-input v-model="roomForm.room_type" />
        </el-form-item>
        <el-form-item label="位置">
          <el-input v-model="roomForm.location" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="roomForm.description" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="roomDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitRoom">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="assetDialogVisible" :title="editingAssetId ? '编辑资产' : '新增资产'" width="640px">
      <el-form :model="assetForm" label-width="100px">
        <el-form-item label="资产名称" required>
          <el-input v-model="assetForm.name" />
        </el-form-item>
        <el-form-item label="资产类型" required>
          <el-input v-model="assetForm.asset_type" placeholder="ups / air_conditioner / rack / power / other" />
        </el-form-item>
        <el-form-item label="所属站点">
          <el-select v-model="assetForm.site_id" clearable filterable placeholder="选择站点" @change="assetForm.room_id = ''">
            <el-option v-for="site in sites" :key="site.id" :label="displaySiteName(site)" :value="site.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="所属机房">
          <el-select v-model="assetForm.room_id" clearable filterable placeholder="选择机房">
            <el-option v-for="room in assetFormRooms" :key="room.id" :label="roomLabel(room)" :value="room.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="绑定类型">
          <el-select v-model="assetForm.device_ref_type" clearable placeholder="选择绑定对象类型">
            <el-option label="摄像头" value="camera" />
            <el-option label="传感器" value="sensor" />
            <el-option label="网关" value="gateway" />
            <el-option label="声纹源" value="audio_source" />
          </el-select>
        </el-form-item>
        <el-form-item label="绑定ID">
          <el-input v-model="assetForm.device_ref_id" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="assetForm.status">
            <el-option label="active" value="active" />
            <el-option label="maintenance" value="maintenance" />
            <el-option label="retired" value="retired" />
          </el-select>
        </el-form-item>
        <el-form-item label="元数据 JSON">
          <el-input v-model="assetMetadataText" type="textarea" :rows="5" placeholder="{&quot;vendor&quot;:&quot;demo&quot;}" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assetDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitAsset">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElMessage,
  ElOption,
  ElPopconfirm,
  ElSelect,
  ElTabPane,
  ElTable,
  ElTableColumn,
  ElTabs,
  ElTag,
  ElTree
} from 'element-plus'
import { systemApi } from '@/api'
import {
  getDisplayLabel,
  getDisplayLocationName,
  getDisplayRoomName
} from '@/utils/monitorDisplay'

const loading = ref(false)
const activeTab = ref('assets')
const assetInventory = ref({ summary: {}, sites: [] })
const sites = ref([])
const rooms = ref([])
const assetRecords = ref([])
const filters = reactive({ siteId: '', roomId: '' })

const siteDialogVisible = ref(false)
const roomDialogVisible = ref(false)
const assetDialogVisible = ref(false)
const editingSiteId = ref('')
const editingRoomId = ref('')
const editingAssetId = ref('')
const assetMetadataText = ref('{}')

const siteForm = reactive({ name: '', code: '', location: '', description: '' })
const roomForm = reactive({ site_id: '', name: '', floor_name: '', room_type: '', location: '', description: '' })
const assetForm = reactive({
  name: '',
  asset_type: 'equipment',
  site_id: '',
  room_id: '',
  device_ref_type: '',
  device_ref_id: '',
  status: 'active'
})

const summaryRows = computed(() => {
  const summary = assetInventory.value.summary || {}
  return [
    { key: 'sites', label: '站点', value: summary.site_count ?? sites.value.length },
    { key: 'rooms', label: '机房', value: summary.room_count ?? rooms.value.length },
    { key: 'assets', label: '资产', value: summary.asset_count ?? assetRecords.value.length },
    { key: 'master', label: '主数据', value: summary.master_data ? '已启用' : '派生视图' }
  ]
})

const filteredRooms = computed(() => {
  if (!filters.siteId) {
    return rooms.value
  }
  return rooms.value.filter((room) => room.site_id === filters.siteId)
})

const assetFormRooms = computed(() => {
  if (!assetForm.site_id) {
    return rooms.value
  }
  return rooms.value.filter((room) => room.site_id === assetForm.site_id)
})

const assetTree = computed(() => {
  const inventorySites = assetInventory.value.sites || []
  if (inventorySites.length > 0) {
    return inventorySites.map((site) => ({
      id: `site-${site.site_id || site.site_name}`,
      label: `${getDisplayLabel(site.site_name, '未命名站点')} (${site.room_count || 0} 间机房)`,
      children: (site.rooms || []).map((room) => ({
        id: `room-${room.room_id || room.room_name}`,
        label: `${getDisplayRoomName(room.room_name)} / 摄像头 ${room.camera_count || 0} / 传感器 ${room.sensor_count || 0} / 资产 ${room.asset_count || 0}`,
        children: (room.assets || []).map((asset) => ({
          id: `asset-${asset.id}`,
          label: `${getDisplayLabel(asset.name || asset.id, '未命名资产')} (${asset.asset_type || 'asset'})`
        }))
      }))
    }))
  }

  return sites.value.map((site) => ({
    id: `site-${site.id}`,
    label: displaySiteName(site),
    children: rooms.value
      .filter((room) => room.site_id === site.id)
      .map((room) => ({
        id: `room-${room.id}`,
        label: displayRoomName(room),
        children: assetRecords.value
          .filter((asset) => asset.room_id === room.id)
          .map((asset) => ({ id: `asset-${asset.id}`, label: `${getDisplayLabel(asset.name, '未命名资产')} (${asset.asset_type})` }))
      }))
  }))
})

async function loadAll() {
  loading.value = true
  try {
    const [inventoryResult, siteResult, roomResult] = await Promise.all([
      systemApi.getAssets(),
      systemApi.getAssetSites(),
      systemApi.getAssetRooms()
    ])
    assetInventory.value = inventoryResult
    sites.value = siteResult.items || []
    rooms.value = roomResult.items || []
    await loadAssetRecords()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '加载资产台账失败')
  } finally {
    loading.value = false
  }
}

async function loadAssetRecords() {
  const result = await systemApi.getAssetRecords({
    site_id: filters.siteId || undefined,
    room_id: filters.roomId || undefined
  })
  assetRecords.value = result.items || []
}

async function refreshAfterMutation() {
  await loadAll()
}

function handleFilterChange() {
  if (filters.roomId && !filteredRooms.value.some((room) => room.id === filters.roomId)) {
    filters.roomId = ''
  }
  loadAssetRecords()
}

function resetSiteForm() {
  editingSiteId.value = ''
  Object.assign(siteForm, { name: '', code: '', location: '', description: '' })
}

function resetRoomForm() {
  editingRoomId.value = ''
  Object.assign(roomForm, { site_id: sites.value[0]?.id || '', name: '', floor_name: '', room_type: '', location: '', description: '' })
}

function resetAssetForm() {
  editingAssetId.value = ''
  Object.assign(assetForm, {
    name: '',
    asset_type: 'equipment',
    site_id: filters.siteId || sites.value[0]?.id || '',
    room_id: filters.roomId || '',
    device_ref_type: '',
    device_ref_id: '',
    status: 'active'
  })
  assetMetadataText.value = '{}'
}

function openSiteDialog(row = null) {
  resetSiteForm()
  if (row) {
    editingSiteId.value = row.id
    Object.assign(siteForm, pickSite(row))
  }
  siteDialogVisible.value = true
}

function openRoomDialog(row = null) {
  resetRoomForm()
  if (row) {
    editingRoomId.value = row.id
    Object.assign(roomForm, pickRoom(row))
  }
  roomDialogVisible.value = true
}

function openAssetDialog(row = null) {
  resetAssetForm()
  if (row) {
    editingAssetId.value = row.id
    Object.assign(assetForm, pickAsset(row))
    assetMetadataText.value = JSON.stringify(row.metadata || {}, null, 2)
  }
  assetDialogVisible.value = true
}

async function submitSite() {
  if (!siteForm.name.trim()) {
    ElMessage.warning('请填写站点名称')
    return
  }
  try {
    if (editingSiteId.value) {
      await systemApi.updateAssetSite(editingSiteId.value, pickSite(siteForm))
    } else {
      await systemApi.createAssetSite(pickSite(siteForm))
    }
    siteDialogVisible.value = false
    await refreshAfterMutation()
    ElMessage.success('站点已保存')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存站点失败')
  }
}

async function submitRoom() {
  if (!roomForm.site_id || !roomForm.name.trim()) {
    ElMessage.warning('请填写所属站点和机房名称')
    return
  }
  try {
    if (editingRoomId.value) {
      await systemApi.updateAssetRoom(editingRoomId.value, pickRoom(roomForm))
    } else {
      await systemApi.createAssetRoom(pickRoom(roomForm))
    }
    roomDialogVisible.value = false
    await refreshAfterMutation()
    ElMessage.success('机房已保存')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存机房失败')
  }
}

async function submitAsset() {
  if (!assetForm.name.trim()) {
    ElMessage.warning('请填写资产名称')
    return
  }

  let metadata
  try {
    metadata = assetMetadataText.value.trim() ? JSON.parse(assetMetadataText.value) : {}
  } catch {
    ElMessage.warning('元数据必须是合法 JSON 对象')
    return
  }

  try {
    const payload = { ...pickAsset(assetForm), metadata }
    if (editingAssetId.value) {
      await systemApi.updateAssetRecord(editingAssetId.value, payload)
    } else {
      await systemApi.createAssetRecord(payload)
    }
    assetDialogVisible.value = false
    await refreshAfterMutation()
    ElMessage.success('资产已保存')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存资产失败')
  }
}

async function deleteSite(id) {
  try {
    await systemApi.deleteAssetSite(id)
    await refreshAfterMutation()
    ElMessage.success('站点已删除')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除站点失败')
  }
}

async function deleteRoom(id) {
  try {
    await systemApi.deleteAssetRoom(id)
    await refreshAfterMutation()
    ElMessage.success('机房已删除')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除机房失败')
  }
}

async function deleteAsset(id) {
  try {
    await systemApi.deleteAssetRecord(id)
    await refreshAfterMutation()
    ElMessage.success('资产已删除')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除资产失败')
  }
}

function pickSite(source) {
  return {
    name: source.name || '',
    code: source.code || '',
    location: source.location || '',
    description: source.description || ''
  }
}

function pickRoom(source) {
  return {
    site_id: source.site_id || '',
    name: source.name || source.room_name || '',
    floor_name: source.floor_name || '',
    room_type: source.room_type || '',
    location: source.location || '',
    description: source.description || ''
  }
}

function pickAsset(source) {
  return {
    name: source.name || '',
    asset_type: source.asset_type || 'equipment',
    site_id: source.site_id || '',
    room_id: source.room_id || '',
    device_ref_type: source.device_ref_type || '',
    device_ref_id: source.device_ref_id || '',
    status: source.status || 'active'
  }
}

function siteName(siteId) {
  const site = sites.value.find((item) => item.id === siteId)
  return site ? displaySiteName(site) : siteId || '-'
}

function roomName(roomId) {
  const room = rooms.value.find((item) => item.id === roomId)
  return room ? displayRoomName(room) : roomId || '-'
}

function roomLabel(room) {
  return `${siteName(room.site_id)} / ${displayRoomName(room)}`
}

function displaySiteName(site = {}) {
  return getDisplayLabel(site.name || site.site_name, '未命名站点')
}

function displayRoomName(room = {}) {
  return getDisplayRoomName(room.name || room.room_name || room.id)
}

onMounted(() => {
  loadAll()
})
</script>

<style scoped lang="scss">
.asset-ledger__header {
  gap: 12px;
}

.asset-ledger__subtitle {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
}

.asset-ledger__actions,
.asset-ledger__toolbar,
.asset-ledger__filters {
  display: flex;
  align-items: center;
  gap: 10px;
}

.asset-ledger__stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.asset-ledger__stat {
  min-height: 82px;
  padding: 14px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fff;
}

.asset-ledger__stat-label {
  color: #64748b;
  font-size: 13px;
}

.asset-ledger__stat-value {
  margin-top: 8px;
  color: #0f172a;
  font-size: 24px;
  font-weight: 700;
}

.asset-ledger__layout {
  display: grid;
  grid-template-columns: minmax(280px, 360px) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.asset-ledger__tree {
  min-height: 520px;
}

.asset-ledger__toolbar {
  justify-content: space-between;
  margin-bottom: 12px;
  color: #64748b;
  font-size: 13px;
}

.asset-ledger__toolbar--wrap {
  flex-wrap: wrap;
}

.asset-ledger__filters {
  flex-wrap: wrap;
}

.asset-ledger__filters :deep(.el-select) {
  width: 180px;
}

@media (max-width: 1000px) {
  .asset-ledger__layout {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .asset-ledger__actions,
  .asset-ledger__toolbar,
  .asset-ledger__filters {
    align-items: stretch;
    flex-direction: column;
    width: 100%;
  }

  .asset-ledger__filters :deep(.el-select) {
    width: 100%;
  }
}
</style>
