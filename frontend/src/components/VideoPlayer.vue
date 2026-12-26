<template>
  <div class="video-player">
    <video
      ref="videoRef"
      controls
      class="player"
      :style="videoStyle"
      @timeupdate="onMediaTimeUpdate"
      @pause="clearClip"
      @ended="clearClip"
    ></video>
    <div v-if="error" class="error">{{ error }}</div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import Hls from 'hls.js'

const props = defineProps<{ src: string; maxHeight?: string }>()

// Optional height cap (e.g. the trim dialog); when omitted the player keeps 16:9.
const videoStyle = computed(() => (props.maxHeight ? { maxHeight: props.maxHeight } : undefined))

const videoRef = ref<HTMLVideoElement>()
const error = ref('')
let hls: Hls | null = null
let manifestReady = false
let pendingSeek: number | null = null
let pendingPreview: { start: number; seconds: number } | null = null
// While a preview clip is playing, playback pauses once currentTime reaches clipStopAt.
let clipStopAt: number | null = null
let clipTimer: number | null = null
let rafId: number | null = null
let previewToken = 0

const clearClip = () => {
  previewToken += 1
  clipStopAt = null
  if (clipTimer !== null) {
    window.clearTimeout(clipTimer)
    clipTimer = null
  }
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
}

function tick() {
  rafId = null
  checkClipEnd()
}

const checkClipEnd = () => {
  const media = videoRef.value
  if (clipStopAt === null || !media) return
  if (media.currentTime >= clipStopAt - 0.02) {
    media.pause()
    clearClip()
    return
  }
  if (rafId === null) rafId = requestAnimationFrame(tick)
}

const onMediaTimeUpdate = () => {
  checkClipEnd()
}

const applyPreview = (startAt: number, seconds: number) => {
  const media = videoRef.value
  if (!media) return
  clearClip()
  const token = previewToken
  clipStopAt = startAt + seconds

  const begin = () => {
    if (token !== previewToken) return
    try {
      media.currentTime = startAt
    } catch {
      // Media timeline not seekable yet; retry once metadata is available.
    }
    media.play().catch(() => {})
    rafId = requestAnimationFrame(tick)
  }

  if (media.readyState >= 1) {
    begin()
  } else {
    media.addEventListener('loadedmetadata', begin, { once: true })
  }

  // Safety net: if playback stalls (buffering), stop after seconds + 4s.
  clipTimer = window.setTimeout(() => {
    media.pause()
    clearClip()
  }, (seconds + 4) * 1000)
}

/**
 * Play `seconds` of video starting at `startAt`, then pause.
 * Uses HLS seeking, so only the segments around `startAt` are fetched.
 */
const previewSegment = (startAt: number, seconds: number) => {
  const media = videoRef.value
  if (!media || !props.src || seconds <= 0) return
  const start = Math.max(startAt, 0)
  if (!manifestReady) {
    pendingPreview = { start, seconds }
    return
  }
  applyPreview(start, seconds)
}

const flushPending = () => {
  const media = videoRef.value
  if (!media) return
  if (pendingPreview) {
    const { start, seconds } = pendingPreview
    pendingPreview = null
    applyPreview(start, seconds)
  } else if (pendingSeek !== null) {
    media.currentTime = pendingSeek
    pendingSeek = null
  }
}

const initPlayer = () => {
  const media = videoRef.value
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
  clearClip()
  pendingSeek = null
  pendingPreview = null
  manifestReady = false
  if (hls) {
    hls.destroy()
    hls = null
  }
  const media = videoRef.value
  if (media) {
    try {
      media.pause()
      media.removeAttribute('src')
      media.load()
    } catch {
      // Media element might already be torn down while unmounting.
    }
  }
}

// Seeking an HLS source makes hls.js fetch only the target segments.
const seek = (seconds: number) => {
  const media = videoRef.value
  if (!media) {
    pendingSeek = seconds
    return
  }
  try {
    media.currentTime = seconds
  } catch {
    pendingSeek = seconds
  }
}

const play = () => {
  clearClip()
  videoRef.value?.play().catch(() => {})
}

watch(
  () => props.src,
  () => {
    destroyPlayer()
    initPlayer()
  }
)

onMounted(initPlayer)
onUnmounted(destroyPlayer)

defineExpose({ seek, play, previewSegment })
</script>

<style scoped>
.video-player {
  width: 100%;
  background: #000;
  border-radius: 8px;
  overflow: hidden;
}
.player {
  display: block;
  width: 100%;
  aspect-ratio: 16/9;
  background: #000;
  object-fit: contain;
}
.error {
  color: #f56c6c;
  text-align: center;
  padding: 20px;
}
</style>
