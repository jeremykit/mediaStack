<template>
  <el-dialog
    v-model="visible"
    title="视频裁剪"
    width="900px"
    top="4vh"
    :close-on-click-modal="false"
    @close="handleClose"
  >
    <div class="trim-dialog-content" v-loading="loading">
      <!-- Video Preview: HLS, only the segments around the target point are fetched -->
      <div class="video-preview-section">
        <h4>视频预览</h4>
        <div class="player-wrap">
          <VideoPlayer v-if="visible" ref="playerRef" :src="videoUrl" max-height="36vh" />
        </div>
        <div class="preview-hint">
          <span>播放走 HLS 分片，仅加载当前位置的分片，不加载整片。</span>
          <div class="try-buttons">
            <el-button size="small" :disabled="!videoUrl" @click="previewBefore">
              试播前 10 秒
            </el-button>
            <el-button size="small" :disabled="!videoUrl" @click="previewAfter">
              试播后 10 秒
            </el-button>
          </div>
        </div>
      </div>

      <!-- Timeline -->
      <div class="timeline-section">
        <h4>选择裁剪范围</h4>
        <div v-if="storyboard && spriteUrl" class="storyboard-block">
          <img
            :src="spriteUrl"
            class="storyboard-strip"
            title="点击缩略帧快速定位剪切点"
            @click="handleStripClick"
          />
        </div>
        <!-- Time ruler: adaptive step, aligned with the slider handle centres -->
        <div v-if="rulerTicks.length" class="timeline-ruler">
          <div
            v-for="tick in rulerTicks"
            :key="tick.time"
            class="ruler-tick"
            :style="{ left: tick.percent + '%' }"
          >
            <span
              class="ruler-label"
              :class="tick.edge ? 'ruler-label-' + tick.edge : ''"
            >{{ tick.label }}</span>
            <span class="ruler-mark"></span>
          </div>
        </div>
        <div class="timeline-slider">
          <el-slider
            v-model="timeRange"
            range
            :min="0"
            :max="videoDuration"
            :step="1"
            :format-tooltip="formatTooltip"
            @input="updateTimeStrings"
            @change="handleSliderChange"
          />
        </div>

        <!-- Time Inputs with 1s steppers -->
        <el-form :model="trimForm" label-width="70px" class="time-form">
          <el-row :gutter="12">
            <el-col :span="9">
              <el-form-item label="开始时间">
                <el-input
                  v-model="startTimeStr"
                  placeholder="HH:MM:SS"
                  @blur="handleStartTimeInput"
                  @keyup.enter="handleStartTimeInput"
                >
                  <template #suffix>
                    <div class="stepper">
                      <button
                        type="button"
                        class="stepper-btn"
                        title="+1 秒"
                        @click="nudgeStart(1)"
                      >
                        <el-icon><ArrowUp /></el-icon>
                      </button>
                      <button
                        type="button"
                        class="stepper-btn"
                        title="-1 秒"
                        @click="nudgeStart(-1)"
                      >
                        <el-icon><ArrowDown /></el-icon>
                      </button>
                    </div>
                  </template>
                </el-input>
              </el-form-item>
            </el-col>
            <el-col :span="9">
              <el-form-item label="结束时间">
                <el-input
                  v-model="endTimeStr"
                  placeholder="HH:MM:SS"
                  @blur="handleEndTimeInput"
                  @keyup.enter="handleEndTimeInput"
                >
                  <template #suffix>
                    <div class="stepper">
                      <button
                        type="button"
                        class="stepper-btn"
                        title="+1 秒"
                        @click="nudgeEnd(1)"
                      >
                        <el-icon><ArrowUp /></el-icon>
                      </button>
                      <button
                        type="button"
                        class="stepper-btn"
                        title="-1 秒"
                        @click="nudgeEnd(-1)"
                      >
                        <el-icon><ArrowDown /></el-icon>
                      </button>
                    </div>
                  </template>
                </el-input>
              </el-form-item>
            </el-col>
            <el-col :span="6">
              <el-form-item label="时长">
                <el-input
                  :value="formatTime(trimDuration)"
                  readonly
                  disabled
                />
              </el-form-item>
            </el-col>
          </el-row>

          <el-form-item label="选项">
            <el-checkbox v-model="trimForm.extract_audio">
              提取音频 (192kbps MP3)
            </el-checkbox>
            <el-checkbox v-model="trimForm.keep_original" style="margin-left: 20px">
              保留原文件
            </el-checkbox>
          </el-form-item>
        </el-form>
      </div>

      <!-- Task Status -->
      <div v-if="taskStatus" class="task-status-section">
        <el-alert
          :type="getTaskAlertType(taskStatus)"
          :closable="false"
          show-icon
        >
          <template #title>
            {{ getTaskStatusText(taskStatus) }}
          </template>
        </el-alert>
        <div v-if="taskError" class="task-error">
          <el-text type="danger">{{ taskError }}</el-text>
        </div>
      </div>
    </div>

    <template #footer>
      <el-button @click="handleClose" :disabled="processing">取消</el-button>
      <el-button
        type="primary"
        @click="handleSubmit"
        :loading="processing"
        :disabled="!isValidRange || processing"
      >
        {{ processing ? '处理中...' : '开始裁剪' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowUp, ArrowDown } from '@element-plus/icons-vue'
import { videoTrimApi, type TrimTaskStatus } from '../api/videoTrim'
import { framesApi, type Storyboard } from '../api/frames'
import VideoPlayer from './VideoPlayer.vue'

interface Props {
  modelValue: boolean
  videoId: number
  videoUrl: string
  duration: number
}

interface Emits {
  (e: 'update:modelValue', value: boolean): void
  (e: 'success'): void
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

const playerRef = ref<InstanceType<typeof VideoPlayer> | null>(null)
const storyboard = ref<Storyboard | null>(null)
const spriteUrl = ref('')
const loading = ref(false)
const processing = ref(false)
const videoDuration = ref(props.duration || 0)
const timeRange = ref<[number, number]>([0, props.duration || 0])
const startTimeStr = ref('00:00:00')
const endTimeStr = ref('00:00:00')
const taskStatus = ref<TrimTaskStatus | null>(null)
const taskError = ref<string | null>(null)
const currentTaskId = ref<number | null>(null)
const pollingInterval = ref<number | null>(null)

// Last committed range, used to tell which handle changed (start vs end).
let rangeSnapshot: [number, number] = [0, props.duration || 0]

const trimForm = ref({
  extract_audio: false,
  keep_original: false
})

const trimDuration = computed(() => {
  return timeRange.value[1] - timeRange.value[0]
})

const isValidRange = computed(() => {
  return timeRange.value[0] < timeRange.value[1] && trimDuration.value > 0
})

const clamp = (value: number, min: number, max: number) => {
  return Math.min(Math.max(value, min), max)
}

// Format seconds to HH:MM:SS
const formatTime = (seconds: number): string => {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = Math.floor(seconds % 60)
  return `${h.toString().padStart(2, '0')}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`
}

// Format tooltip for slider
const formatTooltip = (value: number): string => {
  return formatTime(value)
}

// Parse HH:MM:SS to seconds
const parseTimeString = (timeStr: string): number | null => {
  const parts = timeStr.split(':')
  if (parts.length !== 3) return null

  const h = parseInt(parts[0])
  const m = parseInt(parts[1])
  const s = parseInt(parts[2])

  if (isNaN(h) || isNaN(m) || isNaN(s)) return null
  if (m >= 60 || s >= 60) return null

  return h * 3600 + m * 60 + s
}

// --- Timeline ruler: pick the smallest step that keeps labels from crowding ---
const RULER_STEPS = [
  1, 2, 5, 10, 15, 30, 60, 120, 180, 300, 600, 900, 1800, 3600, 7200,
  14400, 21600, 43200, 86400
]
const RULER_MAX_INTERVALS = 7

interface RulerTick {
  time: number
  percent: number
  label: string
  edge?: 'start' | 'end'
}

// Compact label: mm:ss under an hour, h:mm:ss above.
const formatRulerTime = (seconds: number): string => {
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

const rulerTicks = computed<RulerTick[]>(() => {
  const duration = videoDuration.value
  if (!Number.isFinite(duration) || duration <= 0) return []

  const step = RULER_STEPS.find((s) => duration / s <= RULER_MAX_INTERVALS) ?? RULER_STEPS[RULER_STEPS.length - 1]
  const ticks: RulerTick[] = []
  const count = Math.floor(duration / step)
  for (let i = 0; i <= count; i++) {
    const t = i * step
    ticks.push({
      time: t,
      percent: Math.min((t / duration) * 100, 100),
      label: formatRulerTime(t),
      edge: t <= 0 ? 'start' : t >= duration - 0.0001 ? 'end' : undefined
    })
  }

  const last = ticks[ticks.length - 1]
  if (last && duration - last.time >= Math.max(step * 0.55, 1)) {
    // Show the exact end label only when it does not collide with the last step.
    ticks.push({
      time: duration,
      percent: 100,
      label: formatRulerTime(duration),
      edge: 'end'
    })
  }
  return ticks
})

// Update time strings from range
const updateTimeStrings = () => {
  startTimeStr.value = formatTime(timeRange.value[0])
  endTimeStr.value = formatTime(timeRange.value[1])
}

// --- 1-second preview at the changed boundary (HLS segment, no full load) ---
const previewAt = (t: number, seconds: number) => {
  if (seconds <= 0) return
  playerRef.value?.previewSegment(t, seconds)
}

/**
 * Commit the current range: refresh inputs, and play a 1s clip at the boundary
 * that changed — start → [start, start+1s], end → [end-1s, end].
 */
const commitRange = (prev: [number, number]) => {
  const [start, end] = timeRange.value
  rangeSnapshot = [start, end]
  updateTimeStrings()
  if (start === prev[0] && end === prev[1]) return
  if (start !== prev[0]) {
    previewAt(start, 1)
  } else {
    previewAt(Math.max(end - 1, 0), 1)
  }
}

// --- Storyboard strip (click to move the nearest handle) ---
const revokeFrame = (url: string) => {
  if (url) URL.revokeObjectURL(url)
}

const loadStoryboard = async () => {
  try {
    const meta = (await framesApi.getStoryboard(props.videoId)).data
    storyboard.value = meta
    if (meta.duration > 0) {
      videoDuration.value = Math.floor(meta.duration)
      if (timeRange.value[1] > videoDuration.value) {
        timeRange.value = [timeRange.value[0], videoDuration.value]
      }
      rangeSnapshot = [timeRange.value[0], timeRange.value[1]]
      updateTimeStrings()
    }
    const blob = (await framesApi.getSpriteBlob(props.videoId)).data
    const url = URL.createObjectURL(new Blob([blob], { type: 'image/jpeg' }))
    revokeFrame(spriteUrl.value)
    spriteUrl.value = url
  } catch {
    storyboard.value = null
  }
}

const clearPreview = () => {
  revokeFrame(spriteUrl.value)
  spriteUrl.value = ''
  storyboard.value = null
}

const handleStripClick = (e: MouseEvent) => {
  const rect = (e.currentTarget as HTMLImageElement).getBoundingClientRect()
  if (!rect.width || videoDuration.value <= 0) return
  const t = Math.round(((e.clientX - rect.left) / rect.width) * videoDuration.value)
  const clamped = clamp(t, 0, Math.max(videoDuration.value - 1, 0))
  const prev = rangeSnapshot
  const [start, end] = timeRange.value
  if (Math.abs(clamped - start) <= Math.abs(clamped - end)) {
    if (clamped < end) timeRange.value = [clamped, end]
  } else if (clamped > start) {
    timeRange.value = [start, clamped]
  }
  commitRange(prev)
}

// --- Slider / inputs / steppers ---
const handleSliderChange = () => {
  commitRange(rangeSnapshot)
}

const handleStartTimeInput = () => {
  const seconds = parseTimeString(startTimeStr.value)
  if (seconds !== null && seconds >= 0 && seconds < timeRange.value[1]) {
    const prev = rangeSnapshot
    timeRange.value = [seconds, timeRange.value[1]]
    commitRange(prev)
  } else {
    startTimeStr.value = formatTime(timeRange.value[0])
    ElMessage.warning('开始时间格式不正确或超出范围')
  }
}

const handleEndTimeInput = () => {
  const seconds = parseTimeString(endTimeStr.value)
  if (seconds !== null && seconds > timeRange.value[0] && seconds <= videoDuration.value) {
    const prev = rangeSnapshot
    timeRange.value = [timeRange.value[0], seconds]
    commitRange(prev)
  } else {
    endTimeStr.value = formatTime(timeRange.value[1])
    ElMessage.warning('结束时间格式不正确或超出范围')
  }
}

const nudgeStart = (delta: number) => {
  const prev = rangeSnapshot
  const next = clamp(timeRange.value[0] + delta, 0, Math.max(timeRange.value[1] - 1, 0))
  if (next === timeRange.value[0]) {
    startTimeStr.value = formatTime(timeRange.value[0])
    return
  }
  timeRange.value = [next, timeRange.value[1]]
  commitRange(prev)
}

const nudgeEnd = (delta: number) => {
  const prev = rangeSnapshot
  const next = clamp(
    timeRange.value[1] + delta,
    timeRange.value[0] + 1,
    Math.max(videoDuration.value, timeRange.value[0] + 1)
  )
  if (next === timeRange.value[1]) {
    endTimeStr.value = formatTime(timeRange.value[1])
    return
  }
  timeRange.value = [timeRange.value[0], next]
  commitRange(prev)
}

// --- Trial playback: first / last 10s of the selected range ---
const previewBefore = () => {
  const [start, end] = timeRange.value
  const clip = Math.min(10, end - start)
  if (clip > 0) previewAt(start, clip)
}

const previewAfter = () => {
  const [start, end] = timeRange.value
  const clip = Math.min(10, end - start)
  if (clip > 0) previewAt(Math.max(end - 10, start), clip)
}

// Get task alert type
const getTaskAlertType = (status: TrimTaskStatus): 'info' | 'warning' | 'success' | 'error' => {
  switch (status) {
    case 'pending':
      return 'info'
    case 'processing':
      return 'warning'
    case 'completed':
      return 'success'
    case 'failed':
      return 'error'
    default:
      return 'info'
  }
}

// Get task status text
const getTaskStatusText = (status: TrimTaskStatus): string => {
  switch (status) {
    case 'pending':
      return '任务等待中...'
    case 'processing':
      return '正在裁剪视频，请稍候...'
    case 'completed':
      return '裁剪完成！视频状态已重置为待审核，请重新审核后发布。'
    case 'failed':
      return '裁剪失败'
    default:
      return ''
  }
}

// Start polling task status
const startPolling = (taskId: number) => {
  if (pollingInterval.value) {
    clearInterval(pollingInterval.value)
  }

  pollingInterval.value = window.setInterval(async () => {
    try {
      const response = await videoTrimApi.getTrimTask(taskId)
      const task = response.data
      taskStatus.value = task.status
      taskError.value = task.error_message

      if (task.status === 'completed' || task.status === 'failed') {
        stopPolling()
        processing.value = false

        if (task.status === 'completed') {
          ElMessage.success('视频裁剪完成！')
          setTimeout(() => {
            emit('success')
            handleClose()
          }, 2000)
        } else {
          ElMessage.error('视频裁剪失败：' + (task.error_message || '未知错误'))
        }
      }
    } catch (error) {
      console.error('Failed to poll task status:', error)
    }
  }, 2000)
}

// Stop polling
const stopPolling = () => {
  if (pollingInterval.value) {
    clearInterval(pollingInterval.value)
    pollingInterval.value = null
  }
}

// Handle submit
const handleSubmit = async () => {
  if (!isValidRange.value) {
    ElMessage.warning('请选择有效的裁剪范围')
    return
  }

  try {
    processing.value = true
    taskStatus.value = null
    taskError.value = null

    const response = await videoTrimApi.trimVideo(props.videoId, {
      start_time: timeRange.value[0],
      end_time: timeRange.value[1],
      extract_audio: trimForm.value.extract_audio,
      keep_original: trimForm.value.keep_original
    })

    const task = response.data
    currentTaskId.value = task.id
    taskStatus.value = task.status

    ElMessage.success('裁剪任务已创建，正在处理...')
    startPolling(task.id)
  } catch (error: any) {
    processing.value = false
    const errorMsg = error.response?.data?.detail || '创建裁剪任务失败'
    ElMessage.error(errorMsg)
  }
}

// Handle close
const handleClose = () => {
  stopPolling()
  clearPreview()
  visible.value = false

  // Reset state
  nextTick(() => {
    taskStatus.value = null
    taskError.value = null
    currentTaskId.value = null
    processing.value = false
    trimForm.value = {
      extract_audio: false,
      keep_original: false
    }
  })
}

// Watch for dialog open
watch(visible, (newVal) => {
  if (newVal) {
    // Reset time range when dialog opens
    videoDuration.value = props.duration || 0
    timeRange.value = [0, videoDuration.value]
    rangeSnapshot = [0, videoDuration.value]
    updateTimeStrings()
    nextTick(() => {
      loadStoryboard()
    })
  } else {
    stopPolling()
    clearPreview()
  }
})

onUnmounted(clearPreview)
</script>

<style scoped>
.trim-dialog-content {
  padding: 0;
}

.video-preview-section {
  margin-bottom: 12px;
}

.video-preview-section h4,
.timeline-section h4 {
  margin: 0 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: #303133;
}

.player-wrap {
  width: 100%;
  background: #000;
  border-radius: 4px;
  overflow: hidden;
}

.preview-hint {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
}

.try-buttons {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

.storyboard-block {
  margin-bottom: 6px;
}

.storyboard-strip {
  display: block;
  width: 100%;
  border-radius: 4px;
  cursor: pointer;
  border: 1px solid #ebeef5;
}

.timeline-section {
  margin-bottom: 4px;
}

.timeline-ruler {
  position: relative;
  height: 22px;
  margin: 2px 6px -4px;
  pointer-events: none;
}

.ruler-tick {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 0;
}

.ruler-mark {
  position: absolute;
  left: -0.5px;
  bottom: 0;
  width: 1px;
  height: 6px;
  background: #c0c4cc;
}

.ruler-label {
  position: absolute;
  left: 0;
  bottom: 7px;
  transform: translateX(-50%);
  font-size: 11px;
  line-height: 12px;
  color: #909399;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.ruler-label-start {
  transform: none;
  left: -0.5px;
}

.ruler-label-end {
  transform: translateX(-100%);
  left: 0.5px;
}

.timeline-slider {
  padding: 0 6px;
}

.time-form {
  margin-top: 8px;
}

.time-form :deep(.el-form-item) {
  margin-bottom: 10px;
}

.time-form :deep(.el-form-item__label) {
  font-size: 13px;
}

.stepper {
  display: flex;
  flex-direction: column;
  line-height: 1;
  margin-right: -4px;
}

.stepper-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 14px;
  padding: 0;
  border: none;
  background: transparent;
  color: #909399;
  font-size: 11px;
  cursor: pointer;
}

.stepper-btn:hover {
  color: #409eff;
}

.stepper-btn:active {
  color: #337ecc;
}

.task-status-section {
  margin-top: 8px;
}

.task-error {
  margin-top: 6px;
  padding: 8px;
  background: #fef0f0;
  border-radius: 4px;
}

:deep(.el-slider__runway) {
  height: 8px;
}

:deep(.el-slider__bar) {
  height: 8px;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
}

:deep(.el-slider__button) {
  width: 16px;
  height: 16px;
  border: 2px solid #667eea;
}

/* ==================== Mobile Responsive ==================== */
@media (max-width: 768px) {
  .video-preview-section {
    margin-bottom: 10px !important;
  }

  .preview-hint {
    flex-wrap: wrap !important;
  }

  .timeline-section {
    margin-bottom: 4px !important;
  }

  .timeline-ruler {
    margin-left: 4px !important;
    margin-right: 4px !important;
  }

  .timeline-slider {
    padding: 0 4px !important;
  }

  .time-form :deep(.el-row) {
    display: block !important;
  }

  .time-form :deep(.el-col) {
    width: 100% !important;
    max-width: 100% !important;
    flex: none !important;
    margin-bottom: 4px !important;
  }

  .time-form :deep(.el-form-item) {
    margin-bottom: 6px !important;
  }

  .time-form :deep(.el-form-item__label) {
    font-size: 13px !important;
  }

  .time-form :deep(.el-input),
  .time-form :deep(.el-input__wrapper) {
    width: 100% !important;
  }

  .time-form :deep(.el-checkbox) {
    display: flex !important;
    width: 100% !important;
    margin-bottom: 6px !important;
    margin-left: 0 !important;
    height: 24px !important;
  }

  .time-form :deep(.el-checkbox__label) {
    font-size: 13px !important;
  }

  .task-status-section {
    margin-top: 6px !important;
  }

  .el-alert {
    font-size: 12px !important;
  }

  .el-alert__title {
    font-size: 12px !important;
  }
}
</style>
