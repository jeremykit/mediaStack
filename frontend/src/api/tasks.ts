import api from './index'
import type { Page } from './pagination'

export interface Task {
  id: number
  source_id: number
  status: 'pending' | 'recording' | 'completed' | 'failed' | 'interrupted'
  started_at: string | null
  ended_at: string | null
  file_path: string | null
  file_size: number | null
  duration: number | null
  error_message: string | null
  created_at: string
  source_name?: string
  category_id?: number | null
  category_name?: string | null
  repair_available?: boolean
}

export const tasksApi = {
  list: (params?: { page?: number; page_size?: number }) =>
    api.get<Page<Task>>('/tasks', { params }),
  get: (id: number) => api.get<Task>(`/tasks/${id}`),
  startRecording: (sourceId: number) => api.post<Task>(`/sources/${sourceId}/record/start`),
  stopRecording: (sourceId: number) => api.post<Task>(`/sources/${sourceId}/record/stop`),
  repair: (id: number) => api.post<Task>(`/tasks/${id}/repair`),
  delete: (id: number) => api.delete(`/tasks/${id}`)
}
