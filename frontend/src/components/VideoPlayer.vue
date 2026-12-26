<template>
  <div class="video-player" :class="{ 'is-frameless': !controls }">
    <video
      ref="videoRef"
      :controls="controls"
      class="player"
      :class="{ 'no-controls': !controls }"
      :style="videoStyle"
      @timeupdate="onTimeUpdate"
      @play="onPlay"
      @pause="onPause"
      @ended="onEnded"
      @seeking="onSeeking"
    ></video>
    <div v-if="error" class="error">{{ error }}</div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import Hls from 'hls.js'

const props = withDefaults(defineProps<{ src: string; maxHeight?: string; controls?: boolean }>(), {
  controls: true
})

const emit = defineEmits<{
  (e: 'time', t: number): void
  (e: 'playing-change', playing: boolean): void
  (e: 'skip', payload: { skipped: number; cutNumber?: number }): void
  (e: 'clip-end'): void
}>()

// Optional height cap (e.g. the trim dialog); when omitted the player keeps 16:9.
const videoStyle = computed(() => (props.maxHeight ? { maxHeight: props.maxHeight } : undefined))

interface ClipConfig {
  from: number
  to: number
  skipFrom?: number
  skipTo?: number
  cutNumber?: number
  jumped?: boolean
}

interface PlayRangeOptions {
  skipFrom?: number
  skipTo?: number
  cutNumber?: number
}

const videoRef = ref<HTMLVideoElement>()
const error = ref('')
let hls: Hls | null = null
let manifestReady = false
let pendingSeek: number | null = null
let pendingClip: ClipConfig | null = null
// Active programmatic playback window; playback pauses once currentTime reaches clip.to
// and can jump across [skipFrom, skipTo] (preview of a removed cut's seam).
let clip: ClipConfig | null = null
let clipTimer: number | null = null
let rafId: number | null = null
let lastTime = 0

const currentMedia = () => videoRef.value

const cancelClip = (notify = false) => {
  const hadClip = clip !== null
  clip = null
  if (clipTimer !== null) {
    window.clearTimeout(clipTimer)
    clipTimer = null
  }
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
  if (hadClip && notify) emit('clip-end')
}

const startLoop = () => {
  if (rafId !== null) return
  rafId = requestAnimationFrame(tick)
}

const tick = () => {
  rafId = null
  const media = currentMedia()
  if (!media || media.paused) return
  const now = media.currentTime

  if (clip) {
    if (
      clip.skipFrom != null && clip.skipTo != null && !clip.jumped &&
      lastTime < clip.skipFrom && now >= clip.skipFrom
    ) {
      const skipped = clip.skipTo - clip.skipFrom
      try {
        media.currentTime = clip.skipTo
      } catch {
        // ignore seek failures; playback continues
      }
      clip.jumped = true
      lastTime = clip.skipTo
      emit('skip', { skipped, cutNumber: clip.cutNumber })
      emit('time', clip.skipTo)
      rafId = requestAnimationFrame(tick)
      return
    }
    if (now >= clip.to - 0.02) {
      cancelClip(false)
      media.pause()
      emit('time', Math.max(0, Math.min(now, clip?.to ?? now)))
      emit('clip-end')
      return
    }
    lastTime = now
  } else {
    lastTime = now
  }

  emit('time', now)
  if (!media.paused) rafId = requestAnimationFrame(tick)
}

const onTimeUpdate = () => {
  const media = currentMedia()
  if (!media) return
  emit('time', media.currentTime)
  if (!media.paused) startLoop()
}

const onSeeking = () => {
  const media = currentMedia()
  if (media && !clip) lastTime = media.currentTime
}

const onPlay = () => {
  emit('playing-change', true)
  startLoop()
}

const onPause = () => {
  emit('playing-change', false)
  if (clip) cancelClip(true)
}

const onEnded = () => {
  const media = currentMedia()
  if (media) emit('time', media.duration || media.currentTime)
  emit('playing-change', false)
  if (clip) {
    cancelClip(false)
    emit('clip-end')
  }
}

const applyClip = (config: ClipConfig) => {
  const media = currentMedia()
  if (!media) return
  cancelClip(false)
  clip = { ...config, jumped: false }

  const begin = () => {
    const m = currentMedia()
    if (!m || !clip) return
    const active = clip
    const from = Math.max(0, active.from)
    try {
      m.currentTime = from
    } catch {
      // Media timeline not seekable yet; ignore and play.
    }
    lastTime = from
    emit('time', from)
    m.play().catch(() => {})
    startLoop()
    // Safety net: if playback stalls (buffering), stop after clip length + 4s.
    clipTimer = window.setTimeout(() => {
      if (clip !== active) return
      try { m.pause() } catch { /* ignore */ }
      cancelClip(true)
    }, Math.max(0, active.to - active.from + 4) * 1000)
  }

  if (media.readyState >= 1) {
    begin()
  } else {
    media.addEventListener('loadedmetadata', begin, { once: true })
  }
}

const flushPending = () => {
  const media = currentMedia()
  if (!media) return
  if (pendingSeek !== null) {
    try {
      media.currentTime = pendingSeek
    } catch { /* ignore */ }
    pendingSeek = null
  }
  if (pendingClip) {
    const next = pendingClip
    pendingClip = null
    applyClip(next)
  }
}

const initPlayer = () => {
  const media = currentMedia()
  if (!media || !props.src) return

  error.value = ''
  manifestReady = false

  if (Hls.isSupported()) {
    hls = new Hls()
    hls.on(Hls.Events.ERROR, (_, data) => {
      if (data.fatal) {
        error.value = '视频加载失败'
        destroyPlayer()
      }
    })
    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      manifestReady = true
      flushPending()
    })
    hls.loadSource(props.src)
    hls.attachMedia(media)
  } else if (media.canPlayType('application/vnd.apple.mpegurl')) {
    media.addEventListener(
      'loadedmetadata',
      () => {
        manifestReady = true
        flushPending()
      },
      { once: true }
    )
    media.src = props.src
  }
}

const destroyPlayer = () => {
  cancelClip(false)
  pendingSeek = null
  pendingClip = null
  manifestReady = false
  if (hls) {
    hls.destroy()
    hls = null
  }
  const media = currentMedia()
  if (media) {
    try {
      media.pause()
      media.removeAttribute('src')
      media.load()
    } catch {
      // Media element might already be torn down while unmounting.
    }
  }
  emit('playing-change', false)
}

// Seeking an HLS source makes hls.js fetch only the target segments.
const seek = (seconds: number) => {
  const media = currentMedia()
  const target = Math.max(0, seconds)
  if (!media || !manifestReady) {
    pendingSeek = target
    return
  }
  try {
    media.currentTime = target
    lastTime = target
    emit('time', target)
  } catch {
    pendingSeek = target
  }
}

/**
 * Play the range [from, to] and pause at `to`.
 * Optional skipFrom/skipTo jumps over a removed cut to preview the seam.
 */
const playRange = (from: number, to: number, options: PlayRangeOptions = {}) => {
  if (!props.src || !(to > from)) return
  const clipConfig: ClipConfig = {
    from: Math.max(0, from),
    to,
    skipFrom: options.skipFrom,
    skipTo: options.skipTo,
    cutNumber: options.cutNumber
  }
  if (!manifestReady) {
    pendingClip = clipConfig
    return
  }
  applyClip(clipConfig)
}

/** Back-compat helper: play `seconds` starting at `startAt`, then pause. */
const previewSegment = (startAt: number, seconds: number) => {
  playRange(startAt, startAt + seconds)
}

const play = () => {
  const media = currentMedia()
  if (!media) return
  cancelClip(false)
  media.play().catch(() => {})
}

const pause = () => {
  currentMedia()?.pause()
}

const togglePlay = () => {
  const media = currentMedia()
  if (!media) return
  if (media.paused) {
    cancelClip(false)
    if (media.duration && media.currentTime >= media.duration - 0.05) {
      try { media.currentTime = 0 } catch { /* ignore */ }
    }
    media.play().catch(() => {})
  } else {
    media.pause()
  }
}

const getCurrentTime = () => currentMedia()?.currentTime ?? 0

watch(
  () => props.src,
  () => {
    destroyPlayer()
    initPlayer()
  }
)

onMounted(initPlayer)
onUnmounted(destroyPlayer)

defineExpose({ seek, play, pause, togglePlay, previewSegment, playRange, getCurrentTime })
</script>

<style scoped>
.video-player {
  width: 100%;
  background: #000;
  border-radius: 8px;
  overflow: hidden;
}
.video-player.is-frameless {
  height: 100%;
  background: transparent;
  border-radius: 0;
}
.player {
  display: block;
  width: 100%;
  aspect-ratio: 16/9;
  background: #000;
  object-fit: contain;
}
.player.no-controls {
  height: 100%;
  aspect-ratio: auto;
  background: transparent;
}
.error {
  color: #f56c6c;
  text-align: center;
  padding: 20px;
}
</style>
