import api from './index'
import type { Page } from './pagination'

export interface Category {
  id: number
  name: string
  sort_order: number
  created_at: string
  video_count: number
}

export interface CategoryCreate {
  name: string
  sort_order?: number
}

export interface CategoryUpdate {
  name?: string
  sort_order?: number
}

export const categoriesApi = {
  list: (params?: { page?: number; page_size?: number }) =>
    api.get<Page<Category>>('/categories', { params }),
  create: (data: CategoryCreate) => api.post<Category>('/categories', data),
  update: (id: number, data: CategoryUpdate) => api.put<Category>(`/categories/${id}`, data),
  delete: (id: number) => api.delete(`/categories/${id}`)
}
