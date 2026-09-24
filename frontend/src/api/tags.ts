import api from './index'
import type { Page } from './pagination'

export interface Tag {
  id: number
  name: string
  created_at: string
  video_count: number
}

export interface TagCreate {
  name: string
}

export const tagsApi = {
  list: (params?: { page?: number; page_size?: number }) =>
    api.get<Page<Tag>>('/tags', { params }),
  create: (data: TagCreate) => api.post<Tag>('/tags', data),
  delete: (id: number) => api.delete(`/tags/${id}`)
}
