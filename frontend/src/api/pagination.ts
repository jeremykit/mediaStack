/** Generic paginated API response, mirrors backend app.schemas.page.PageResponse. */
export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  total_pages: number
}
