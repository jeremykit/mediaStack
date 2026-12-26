<template>
  <div class="tasks-page">
    <div class="page-header">
      <h2>录制任务</h2>
      <el-button @click="loadTasks" :loading="loading">刷新</el-button>
    </div>

    <el-table :data="tasks" v-loading="loading" stripe>
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="source_name" label="直播源" width="100" show-overflow-tooltip />
      <el-table-column label="分类" width="120">
        <template #default="{ row }">
          <el-tag v-if="row.category_name" size="small">{{ row.category_name }}</el-tag>
          <el-tag v-else size="small" type="info">未分类</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="status" label="状态" width="120">
        <template #default="{ row }">
          <el-tag :type="statusType(row.status)">{{ statusText(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="started_at" label="开始时间" width="180">
        <template #default="{ row }">{{ formatTime(row.started_at) }}</template>
      </el-table-column>
      <el-table-column prop="ended_at" label="结束时间" width="180">
        <template #default="{ row }">{{ formatTime(row.ended_at) }}</template>
      </el-table-column>
      <el-table-column prop="duration" label="时长" width="100">
        <template #default="{ row }">{{ formatTaskDuration(row) }}</template>
      </el-table-column>
      <el-table-column prop="file_size" label="文件大小" width="120">
        <template #default="{ row }">{{ formatSize(row.file_size) }}</template>
      </el-table-column>
      <el-table-column prop="error_message" label="录制结果信息" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">
          <span
            v-if="row.error_message"
            class="result-text"
            :class="isResultSuccess(row) ? 'is-success' : 'is-error'"
          >{{ formatResultMessage(row) }}</span>
          <span v-else>-</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" fixed="right" width="170">
        <template #default="{ row }">
          <el-button
            v-if="row.status === 'recording'"
            size="small"
            type="danger"
            @click="handleStop(row)"
            :loading="row.stopping"
          >停止</el-button>
          <template v-else>
            <el-button
              v-if="row.repair_available || row.status === 'failed' || row.status === 'interrupted'"
              size="small"
              type="primary"
              link
              @click="handleRepair(row)"
              :loading="row.repairing"
            >修复</el-button>
            <el-button
              size="small"
              type="danger"
              @click="handleDelete(row)"
              :loading="row.deleting"
              link
            >删除</el-button>
          </template>
        </template>
      </el-table-column>
    </el-table>

    <!-- Mobile Card Layout -->
    <div class="mobile-task-cards" v-loading="loading">
      <div
        v-for="task in tasks"
        :key="task.id"
        class="task-card"
      >
        <div class="task-card-header">
          <div class="task-card-title">
            <div class="task-card-name">{{ task.source_name || '未知来源' }}</div>
            <div class="task-card-id">ID: {{ task.id }}</div>
          </div>
          <el-tag :type="statusType(task.status)">{{ statusText(task.status) }}</el-tag>
        </div>

        <div class="task-card-row" v-if="task.category_name">
          <span class="task-card-label">分类</span>
          <el-tag size="small">{{ task.category_name }}</el-tag>
        </div>

        <div class="task-card-row">
          <span class="task-card-label">开始</span>
          <span class="task-card-value">{{ formatTime(task.started_at) }}</span>
        </div>

        <div class="task-card-row">
          <span class="task-card-label">结束</span>
          <span class="task-card-value">{{ formatTime(task.ended_at) }}</span>
        </div>

        <div class="task-card-row">
          <span class="task-card-label">时长</span>
          <span class="task-card-value">{{ formatTaskDuration(task) }}</span>
        </div>

        <div class="task-card-row" v-if="task.file_size">
          <span class="task-card-label">大小</span>
          <span class="task-card-value">{{ formatSize(task.file_size) }}</span>
        </div>

        <div class="task-card-row" v-if="task.error_message">
          <span class="task-card-label">结果信息</span>
          <span
            class="task-card-value result-text"
            :class="isResultSuccess(task) ? 'is-success' : 'is-error'"
          >{{ formatResultMessage(task) }}</span>
        </div>

        <div class="task-card-actions">
          <el-button
            v-if="task.status === 'recording'"
            type="danger"
            size="small"
            @click="handleStop(task)"
            :loading="task.stopping"
            style="width: 100%"
          >停止录制</el-button>
          <template v-else>
            <el-button
              v-if="task.repair_available || task.status === 'failed' || task.status === 'interrupted'"
              type="primary"
              size="small"
              @click="handleRepair(task)"
              :loading="task.repairing"
              style="width: 100%; margin-bottom: 8px"
            >尝试修复</el-button>
            <el-button
              type="danger"
              size="small"
              @click="handleDelete(task)"
              :loading="task.deleting"
              style="width: 100%"
            >删除</el-button>
          </template>
        </div>
      </div>

      <div v-if="tasks.length === 0 && !loading" class="empty-state">
        <p>暂无录制任务</p>
      </div>
    </div>

    <!-- Pagination -->
    <el-pagination
      class="list-pagination"
      background
      layout="total, sizes, prev, pager, next, jumper"
      :total="total"
      v-model:current-page="currentPage"
      v-model:page-size="pageSize"
      :page-sizes="[10, 15, 30, 50]"
      @current-change="loadTasks"
      @size-change="loadTasks"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { tasksApi, type Task } from '../../api/tasks'

const tasks = ref<(Task & { stopping?: boolean; deleting?: boolean; repairing?: boolean })[]>([])
const loading = ref(false)
const currentPage = ref(1)
const pageSize = ref(15)
const total = ref(0)
let refreshTimer: number | null = null
// Ticking clock so a recording task shows its elapsed time (now - started_at).
const now = ref(Date.now())
let clockTimer: number | null = null

// 录制成功但旧数据状态仍为 interrupted 时，按转封装成功记录识别
const isResultSuccess = (row: Task) =>
  row.status === 'completed' ||
  (row.status === 'interrupted' && (row.error_message || '').includes('remuxed to standard faststart MP4'))

const formatResultMessage = (row: Task) =>
  `【${isResultSuccess(row) ? '成功' : '异常'}】${row.error_message}`

const loadTasks = async () => {
  loading.value = true
  try {
    const { data } = await tasksApi.list({ page: currentPage.value, page_size: pageSize.value })
    tasks.value = data.items
    total.value = data.total
  } catch {
    ElMessage.error('加载失败')
  } finally {
    loading.value = false
  }
}

const handleStop = async (row: Task & { stopping?: boolean }) => {
  try {
    await ElMessageBox.confirm(
      `确定要停止录制 "${row.source_name || '该直播源'}" 吗？停止后当前录像会自动收尾（转封装并校验），请稍候等待完成。`,
      '确认停止录制',
      { confirmButtonText: '停止录制', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }

  row.stopping = true
  try {
    await tasksApi.stopRecording(row.source_id)
    ElMessage.success('已请求停止录制，正在收尾（稍后可在任务列表查看结果）')
    loadTasks()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '停止失败')
  } finally {
    row.stopping = false
  }
}

const handleRepair = async (row: Task & { repairing?: boolean }) => {
  try {
    await ElMessageBox.confirm(
      `分片 MP4 将用 FFmpeg 转封装（视频无损）；音频缺 AAC 配置（会导致 /vod/ 404）将仅重编码音频、视频流直接拷贝；普通 MP4 缺索引则使用 untrunc + 同源参考录制。原文件不会被修改。确定修复任务 ${row.id} 吗？`,
      '确认修复',
      { confirmButtonText: '开始修复', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }

  row.repairing = true
  try {
    await tasksApi.repair(row.id)
    ElMessage.success('修复已在后台开始，稍后刷新查看结果')
    loadTasks()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '发起修复失败')
  } finally {
    row.repairing = false
  }
}

const handleDelete = async (row: Task & { deleting?: boolean }) => {
  try {
    await ElMessageBox.confirm(
      `确定要删除录制任务 "${row.source_name}" 吗？仅删除这条任务记录，「录制管理」中对应的视频及文件不受影响；没有关联视频的残留录制文件会一并清理。`,
      '确认删除',
      {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )
  } catch {
    return
  }

  row.deleting = true
  try {
    await tasksApi.delete(row.id)
    ElMessage.success('删除成功')
    loadTasks()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  } finally {
    row.deleting = false
  }
}

const statusType = (status: string) => ({
  pending: 'info', recording: 'warning', completed: 'success', failed: 'danger', interrupted: 'info'
}[status] || 'info')

const statusText = (status: string) => ({
  pending: '等待中', recording: '录制中', completed: '已完成', failed: '失败', interrupted: '已中断'
}[status] || status)

const formatTime = (time: string | null) => time ? new Date(time).toLocaleString('zh-CN') : '-'

const formatDuration = (seconds: number | null | undefined) => {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '-'
  const total = Math.max(0, Math.floor(seconds))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`
}

// An in-progress recording has no stored duration yet: show elapsed = now - started_at.
const formatTaskDuration = (task: Task) => {
  if (task.status === 'recording' && task.started_at) {
    const started = new Date(task.started_at).getTime()
    if (!Number.isNaN(started)) {
      return formatDuration(Math.max(0, Math.floor((now.value - started) / 1000)))
    }
  }
  return formatDuration(task.duration)
}

const formatSize = (bytes: number | null) => {
  if (!bytes) return '-'
  const units = ['B', 'KB', 'MB', 'GB']
  let i = 0, size = bytes
  while (size >= 1024 && i < units.length - 1) { size /= 1024; i++ }
  return `${size.toFixed(1)} ${units[i]}`
}

onMounted(() => {
  loadTasks()
  refreshTimer = window.setInterval(loadTasks, 5000)
  clockTimer = window.setInterval(() => {
    now.value = Date.now()
  }, 1000)
})

onUnmounted(() => {
  if (refreshTimer) clearInterval(refreshTimer)
  if (clockTimer) clearInterval(clockTimer)
})
</script>

<style scoped>
.tasks-page {
  padding: 0;
}

.list-pagination {
  margin-top: 20px;
  justify-content: center;
}

.list-pagination :deep(.el-pagination__total),
.list-pagination :deep(.el-pagination__sizes) {
  color: rgba(255, 255, 255, 0.7);
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}

.page-header h2 {
  font-size: 20px;
  font-weight: 600;
  color: #fff;
  margin: 0;
}

/* Override Element Plus table styles for dark theme */
:deep(.el-table) {
  background: rgba(15, 20, 35, 0.6);
  backdrop-filter: blur(20px);
  border: 1px solid rgba(255, 255, 255, 0.05);
  border-radius: 12px;
  overflow: hidden;
  color: #e4e7eb;
}

:deep(.el-table__header-wrapper) {
  background: rgba(233, 69, 96, 0.05);
}

:deep(.el-table th.el-table__cell) {
  background: transparent;
  color: rgba(255, 255, 255, 0.7);
  font-weight: 600;
  font-size: 13px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.1);
}

:deep(.el-table tr) {
  background: transparent;
}

:deep(.el-table__row) {
  transition: all 0.3s ease;
}

:deep(.el-table__row:hover > td) {
  background: rgba(233, 69, 96, 0.08) !important;
}

:deep(.el-table td.el-table__cell) {
  border-bottom: 1px solid rgba(255, 255, 255, 0.03);
  color: #e4e7eb;
}

:deep(.el-table--striped .el-table__body tr.el-table__row--striped td) {
  background: rgba(255, 255, 255, 0.02);
}

:deep(.el-table__empty-block) {
  background: transparent;
}

:deep(.el-table__empty-text) {
  color: rgba(255, 255, 255, 0.4);
}

/* Button styles */
:deep(.el-button) {
  border-radius: 8px;
  font-weight: 500;
  transition: all 0.3s ease;
}

:deep(.el-button--primary) {
  background: linear-gradient(135deg, #E94560 0%, #8B5CF6 100%);
  border: none;
  box-shadow: 0 4px 12px rgba(233, 69, 96, 0.3);
}

:deep(.el-button--primary:hover) {
  transform: translateY(-2px);
  box-shadow: 0 6px 16px rgba(233, 69, 96, 0.4);
}

:deep(.el-button--danger) {
  background: rgba(239, 68, 68, 0.2);
  border: 1px solid rgba(239, 68, 68, 0.4);
  color: #ef4444;
}

:deep(.el-button--danger:hover) {
  background: rgba(239, 68, 68, 0.3);
  border-color: rgba(239, 68, 68, 0.6);
}

:deep(.el-button--small) {
  padding: 6px 12px;
  font-size: 13px;
}

/* Tag styles */
:deep(.el-tag) {
  border-radius: 6px;
  border: none;
  font-weight: 500;
  font-size: 12px;
  padding: 4px 12px;
}

:deep(.el-tag--info) {
  background: rgba(107, 114, 128, 0.2);
  color: #9ca3af;
}

:deep(.el-tag--warning) {
  background: rgba(245, 158, 11, 0.2);
  color: #f59e0b;
}

:deep(.el-tag--success) {
  background: rgba(16, 185, 129, 0.2);
  color: #10b981;
}

:deep(.el-tag--danger) {
  background: rgba(239, 68, 68, 0.2);
  color: #ef4444;
}

/* Loading overlay */
:deep(.el-loading-mask) {
  background: rgba(10, 14, 26, 0.8);
  backdrop-filter: blur(4px);
}

:deep(.el-loading-spinner .circular) {
  stroke: #E94560;
}

/* ==================== Mobile Responsive ==================== */
@media (max-width: 768px) {
  .page-header {
    flex-direction: column;
    align-items: flex-start;
    gap: 12px;
  }

  .page-header h2 {
    font-size: 18px;
  }

  .page-header .el-button {
    width: 100%;
  }

  /* Hide default table on mobile */
  :deep(.el-table) {
    display: none;
  }

  .empty-state {
    text-align: center;
    padding: 40px 20px;
    color: rgba(255, 255, 255, 0.4);
  }
}

@media (min-width: 769px) {
  .mobile-task-cards {
    display: none !important;
  }
}

/* Mobile Card Layout */
@media (max-width: 768px) {
  .mobile-task-cards {
    display: block !important;
  }

  .task-card {
    background: rgba(15, 20, 35, 0.8);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 12px;
    backdrop-filter: blur(10px);
  }

  .task-card-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: 12px;
    padding-bottom: 12px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  }

  .task-card-title {
    flex: 1;
    min-width: 0;
  }

  .task-card-name {
    font-size: 16px;
    font-weight: 600;
    color: #fff;
    margin-bottom: 4px;
  }

  .task-card-id {
    font-size: 12px;
    color: rgba(255, 255, 255, 0.4);
    font-family: var(--font-mono);
  }

  .task-card-row {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 10px;
    font-size: 14px;
  }

  .task-card-row:last-child {
    margin-bottom: 0;
  }

  .task-card-label {
    color: rgba(255, 255, 255, 0.5);
    font-size: 12px;
    min-width: 50px;
  }

  .task-card-value {
    flex: 1;
    color: #e4e7eb;
  }

  .task-card-actions {
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
  }
}

.result-text {
  font-size: 12px;
  word-break: break-all;
}

.result-text.is-success {
  color: #10b981;
}

.result-text.is-error {
  color: var(--el-color-danger);
}
</style>
