import api from './index'

export interface Storyboard {
  sprite_url: string
  duration: number
  count: number
  times: number[]
  width: number
  height: number
}

export const framesApi = {
  // One JPEG at a timestamp; fetched as a blob so the JWT header is included.
  getFrameBlob: (videoId: number, t: number) =>
    api.get<Blob>(`/videos/${videoId}/frame`, { params: { t }, responseType: 'blob' }),

  // Storyboard metadata; builds the sprite once on the server.
  getStoryboard: (videoId: number) =>
    api.get<Storyboard>(`/videos/${videoId}/storyboard`),

  getSpriteBlob: (videoId: number) =>
    api.get<Blob>(`/videos/${videoId}/storyboard/sprite`, { responseType: 'blob' })
}
