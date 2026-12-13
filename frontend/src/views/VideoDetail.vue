<template>
  <div class="video-detail" v-loading="loading">
    <!-- Player Section -->
    <div class="player-section" v-if="video">
      <!-- Video/Audio Mode Toggle -->
      <div class="player-mode-toggle" v-if="audioInfo?.has_audio">
        <el-radio-group v-model="playMode" size="small">
          <el-radio-button value="video">视频模式</el-radio-button>
          <el-radio-button value="audio">音频模式</el-radio-button>
        </el-radio-group>
      </div>

      <!-- Video Player -->
      <div v-show="playMode === 'video'">
        <VideoPlayer :src="playUrl" />
      </div>

      <!-- Audio Player -->
      <div v-show="playMode === 'audio'" class="audio-player-container">
        <!-- Use WaveformPlayer for pure audio files -->
        <WaveformPlayer
          v-if="video.file_type === 'audio'"
          :audio-url="audioDownloadUrl"
          :cover="video.thumbnail ?? undefined"
        />
        <!-- Use simple HTML5 audio player for video files in audio mode -->
        <template v-else>
          <div class="audio-cover" v-if="video.thumbnail">
            <img :src="video.thumbnail" alt="封面" />
          </div>
          <div class="audio-cover audio-cover-placeholder" v-else>
            <el-icon :size="64"><Headset /></el-icon>
          </div>
          <audio
            ref="audioRef"
            :src="audioDownloadUrl"
            controls
            class="audio-player"
          ></audio>
        </template>
      </div>
    </div>

    <!-- Info Section -->
    <div class="info-section" v-if="video">
      <h1>{{ video.title }}</h1>
      <div class="meta">
        <span>{{ video.view_count }} 次观看</span>
        <span>{{ formatDate(video.created_at) }}</span>
        <span>{{ formatDuration(video.duration) }}</span>
        <span>{{ formatSize(video.file_size) }}</span>
      </div>

      <!-- Play URL Copy (admin only) -->
      <div class="play-url-actions" v-if="authStore.isLoggedIn">
        <el-button
          class="copy-play-url-btn"
          type="primary"
          :icon="CopyDocument"
          @click="handleCopyPlayUrl"
        >
          复制播放地址
        </el-button>
        <code class="play-url-text">{{ absolutePlayUrl || '播放地址加载中...' }}</code>
      </div>

      <!-- Description -->
      <div class="description" v-if="video.description">
        <p>{{ video.description }}</p>
      </div>

      <!-- Audio Download -->
      <div class="audio-actions" v-if="audioInfo">
        <template v-if="audioInfo.has_audio">
          <el-button
            type="primary"
            :icon="Download"
            @click="handleDownloadAudio"
          >
            下载音频 {{ audioInfo.file_size ? `(${formatSize(audioInfo.file_size)})` : '' }}
          </el-button>
        </template>
        <template v-else-if="audioInfo.task">
          <el-tag v-if="audioInfo.task.status === 'pending'" type="info">
            音频提取等待中...
          </el-tag>
          <el-tag v-else-if="audioInfo.task.status === 'processing'" type="warning">
            音频提取中...
          </el-tag>
          <el-tag v-else-if="audioInfo.task.status === 'failed'" type="danger">
            音频提取失败
          </el-tag>
        </template>
      </div>

      <!-- Category and Tags -->
      <div class="tags-section" v-if="video.category || video.tags?.length">
        <el-tag v-if="video.category" type="primary" class="category-tag">
          {{ video.category.name }}
        </el-tag>
        <el-tag
          v-for="tag in video.tags"
          :key="tag.id"
          type="info"
          class="video-tag"
        >
          {{ tag.name }}
        </el-tag>
      </div>
    </div>

    <!-- Extensions Section -->
    <div class="extensions-section" v-if="video">
      <!-- Images Carousel -->
      <div class="extension-block" v-if="images.length > 0">
        <h3>相关图片</h3>
        <el-carousel
          :interval="5000"
          type="card"
          height="200px"
          v-if="images.length > 1"
        >
          <el-carousel-item v-for="image in images" :key="image.id">
            <el-image
              :src="image.image_url"
              fit="cover"
              :preview-src-list="images.map(i => i.image_url)"
              :initial-index="images.findIndex(i => i.id === image.id)"
              class="carousel-image"
            />
          </el-carousel-item>
        </el-carousel>
        <div v-else class="single-image">
          <el-image
            :src="images[0].image_url"
            fit="contain"
            :preview-src-list="[images[0].image_url]"
            class="single-image-display"
          />
        </div>
      </div>

      <!-- Texts -->
      <div class="extension-block" v-if="texts.length > 0">
        <h3>相关内容</h3>
        <el-collapse>
          <el-collapse-item
            v-for="text in texts"
            :key="text.id"
            :title="text.title"
            :name="text.id"
          >
            <div class="text-content">{{ text.content }}</div>
          </el-collapse-item>
        </el-collapse>
      </div>

      <!-- Links -->
      <div class="extension-block" v-if="links.length > 0">
        <h3>相关链接</h3>
        <div class="links-list">
          <div v-for="link in links" :key="link.id" class="link-item">
            <el-link :href="link.url" target="_blank" type="primary">
              {{ link.title }}
            </el-link>
          </div>
        </div>
      </div>
    </div>

    <el-button @click="$router.back()" style="margin-top: 20px">返回</el-button>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Download, Headset, CopyDocument } from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import { videosApi, type Video } from '../api/videos'
import { audioApi, type AudioInfo } from '../api/audio'
import {
  videoExtensionsApi,
  type VideoImage,
  type VideoText,
  type VideoLink
} from '../api/videoExtensions'
import VideoPlayer from '../components/VideoPlayer.vue'
import WaveformPlayer from '../components/WaveformPlayer.vue'

const route = useRoute()
const authStore = useAuthStore()
const video = ref<Video | null>(null)
const playUrl = ref('')
// Raw playback address returned by the backend (/vod/.../index.m3u8 or /audio/...)
const streamUrl = ref('')
const loading = ref(false)

// Absolute playback address suitable for external players
const absolutePlayUrl = computed(() => {
  if (!streamUrl.value) return ''
  try {
    return new URL(streamUrl.value, window.location.origin).href
  } catch {
    return streamUrl.value
  }
})

// Audio state
const audioInfo = ref<AudioInfo | null>(null)
const playMode = ref<'video' | 'audio'>('video')
const audioRef = ref<HTMLAudioElement>()

// Extensions state
const images = ref<VideoImage[]>([])
const texts = ref<VideoText[]>([])
const links = ref<VideoLink[]>([])

const audioDownloadUrl = computed(() => {
  if (!video.value) return ''
  return audioApi.getDownloadUrl(video.value.id)
})

const loadVideo = async () => {
  const id = Number(route.params.id)
  if (isNaN(id)) {
    console.error('Invalid video ID')
    return
  }

  loading.value = true
  try {
    const videoRes = await videosApi.get(id)
    video.value = videoRes.data

    const playRes = await videosApi.getPlayUrl(id)
    playUrl.value = playRes.data.hls_url ?? ''
    streamUrl.value = playRes.data.hls_url ?? playRes.data.audio_url ?? ''

    videosApi.incrementView(id).catch(() => {})

    // Load audio info
    loadAudioInfo(id)

    // Load extensions
    loadExtensions(id)
  } catch (e) {
    console.error('Failed to load video', e)
  } finally {
    loading.value = false
  }
}

const loadAudioInfo = async (videoId: number) => {
  try {
    const res = await audioApi.getAudioInfo(videoId)
    audioInfo.value = res.data

    // If audio is being processed, poll for updates
    if (audioInfo.value?.task?.status === 'pending' || audioInfo.value?.task?.status === 'processing') {
      setTimeout(() => loadAudioInfo(videoId), 3000)
    }
  } catch (e) {
    console.error('Failed to load audio info', e)
  }
}

const loadExtensions = async (videoId: number) => {
  try {
    const [imagesRes, textsRes, linksRes] = await Promise.all([
      videoExtensionsApi.listImages(videoId),
      videoExtensionsApi.listTexts(videoId),
      videoExtensionsApi.listLinks(videoId)
    ])
    images.value = imagesRes.data
    texts.value = textsRes.data
    links.value = linksRes.data
  } catch (e) {
    console.error('Failed to load extensions', e)
  }
}

const handleDownloadAudio = () => {
  if (!video.value) return
  window.open(audioDownloadUrl.value, '_blank')
}

// navigator.clipboard is only available in secure contexts (https / localhost),
// fall back to a hidden textarea for plain-http deployments.
const writeToClipboard = async (text: string) => {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text)
    return
  }
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.select()
  try {
    if (!document.execCommand('copy')) throw new Error('execCommand copy failed')
  } finally {
    document.body.removeChild(textarea)
  }
}

const handleCopyPlayUrl = async () => {
  const url = absolutePlayUrl.value
  if (!url) {
    ElMessage.warning('播放地址尚未加载')
    return
  }
  try {
    await writeToClipboard(url)
    ElMessage.success('播放地址已复制')
  } catch (e) {
    console.error('Failed to copy play url', e)
    ElMessage.error('复制失败，请手动复制地址')
  }
}

const formatDate = (date: string) => new Date(date).toLocaleString('zh-CN')
const formatDuration = (seconds: number | null) => {
  if (!seconds) return ''
  const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = seconds % 60
  return h > 0 ? `${h}小时${m}分${s}秒` : `${m}分${s}秒`
}
const formatSize = (bytes: number | null) => {
  if (!bytes) return ''
  const units = ['B', 'KB', 'MB', 'GB']
  let i = 0, size = bytes
  while (size >= 1024 && i < 3) { size /= 1024; i++ }
  return `${size.toFixed(1)} ${units[i]}`
}

// Watch for play mode changes
watch(playMode, (mode) => {
  if (mode === 'audio' && audioRef.value) {
    // Optionally auto-play audio when switching to audio mode
  }
})

onMounted(loadVideo)
</script>

<style scoped>
.video-detail {
  min-height: 100vh;
  background: linear-gradient(135deg, #FFF5F7 0%, #FFF9E6 50%, #F0F9FF 100%);
  font-family: var(--font-home);
  padding: 40px 20px 60px;
}

.player-section {
  max-width: 1000px;
  margin: 0 auto 32px;
  background: white;
  border-radius: 24px;
  padding: 24px;
  box-shadow: 0 8px 32px rgba(255, 107, 157, 0.15);
}

.player-mode-toggle {
  margin-bottom: 16px;
  text-align: center;
}

.audio-player-container {
  background: linear-gradient(135deg, #FF6B9D 0%, #FFA06B 100%);
  border-radius: 20px;
  padding: 40px 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.audio-cover {
  width: 200px;
  height: 200px;
  border-radius: 50%;
  overflow: hidden;
  margin-bottom: 24px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
}

.audio-cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.audio-cover-placeholder {
  background: rgba(255, 255, 255, 0.2);
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
}

.audio-player {
  width: 100%;
  max-width: 400px;
}

.info-section {
  max-width: 1000px;
  margin: 0 auto 32px;
  background: white;
  border-radius: 24px;
  padding: 32px;
  box-shadow: 0 8px 32px rgba(255, 107, 157, 0.15);
}

.info-section h1 {
  margin: 0 0 16px;
  font-size: 28px;
  font-weight: 700;
  color: #333;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  color: #999;
  margin-bottom: 20px;
  font-size: 14px;
}

.description {
  margin-bottom: 20px;
  color: #666;
  line-height: 1.8;
  font-size: 15px;
}

.description p {
  margin: 0;
  white-space: pre-wrap;
}

.audio-actions {
  margin-bottom: 20px;
}

.tags-section {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.category-tag {
  font-weight: 500;
  background: linear-gradient(135deg, #FF6B9D 0%, #FFA06B 100%);
  border: none;
  color: white;
}

.video-tag {
  background: linear-gradient(135deg, #63B3ED 0%, #4299E1 100%);
  border: none;
  color: white;
}

/* Extensions Section */
.extensions-section {
  max-width: 1000px;
  margin: 0 auto 32px;
  background: white;
  border-radius: 24px;
  padding: 32px;
  box-shadow: 0 8px 32px rgba(255, 107, 157, 0.15);
}

.extension-block {
  margin-bottom: 32px;
}

.extension-block:last-child {
  margin-bottom: 0;
}

.extension-block h3 {
  margin: 0 0 20px;
  font-size: 20px;
  font-weight: 700;
  color: #333;
}

.carousel-image {
  width: 100%;
  height: 100%;
  cursor: pointer;
}

.single-image {
  text-align: center;
}

.single-image-display {
  max-width: 100%;
  max-height: 400px;
  border-radius: 16px;
}

.text-content {
  white-space: pre-wrap;
  color: #666;
  line-height: 1.8;
}

.links-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.link-item {
  padding: 12px 16px;
  background: #FFF5F7;
  border-radius: 12px;
  transition: all 0.3s ease;
}

.link-item:hover {
  background: #FFE0E8;
  transform: translateX(4px);
}

/* Back Button */
.video-detail :deep(.el-button) {
  max-width: 1000px;
  margin: 0 auto;
  display: block;
  background: white;
  border: 2px solid #FFE0E8;
  color: #FF6B9D;
  border-radius: 50px;
  padding: 12px 32px;
  font-weight: 600;
  transition: all 0.3s ease;
}

.video-detail :deep(.el-button:hover) {
  background: linear-gradient(135deg, #FF6B9D 0%, #FFA06B 100%);
  border-color: transparent;
  color: white;
  transform: translateY(-2px);
  box-shadow: 0 4px 16px rgba(255, 107, 157, 0.3);
}

/* Admin-only play URL copy */
.play-url-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 20px;
  padding: 14px 16px;
  background: #FFF5F7;
  border-radius: 12px;
}

.video-detail :deep(.el-button.copy-play-url-btn) {
  display: inline-flex;
  margin: 0;
  max-width: none;
  flex-shrink: 0;
  background: linear-gradient(135deg, #FF6B9D 0%, #FFA06B 100%);
  border: none;
  color: white;
  border-radius: 24px;
  padding: 10px 20px;
}

.play-url-text {
  flex: 1 1 260px;
  min-width: 0;
  color: #888;
  font-size: 13px;
  line-height: 1.5;
  word-break: break-all;
  user-select: all;
}

@media (max-width: 768px) {
  .play-url-actions {
    padding: 12px;
  }
}
</style>
