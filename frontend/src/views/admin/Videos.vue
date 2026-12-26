<template>
  <VideoManagementPanel ref="panelRef" source-type="uploaded" title="视频管理">
    <template #header-actions>
      <el-button type="primary" @click="showUploadDialog = true">上传文件</el-button>
    </template>
  </VideoManagementPanel>
  <UploadDialog v-model="showUploadDialog" @uploaded="handleUploaded" />
</template>

<script setup lang="ts">
import { ref } from 'vue'
import VideoManagementPanel from '../../components/VideoManagementPanel.vue'
import UploadDialog from '../../components/UploadDialog.vue'

const panelRef = ref<InstanceType<typeof VideoManagementPanel> | null>(null)
const showUploadDialog = ref(false)

const handleUploaded = () => {
  panelRef.value?.refresh()
}
</script>
