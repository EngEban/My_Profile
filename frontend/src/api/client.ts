import axios from 'axios'

export class ApiError extends Error {
  status?: number
  code?: string
  constructor(message: string, status?: number, code?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
  timeout: 15000,
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status as number | undefined
    const detail = error?.response?.data?.detail
    const message = typeof detail === 'string'
      ? detail
      : status === 404 ? 'The requested content was not found.'
      : status && status >= 500 ? 'The server could not complete the request. Please try again.'
      : error?.code === 'ECONNABORTED' ? 'The request timed out. Please try again.'
      : !error?.response ? 'Unable to connect. Check your internet or server connection and retry.'
      : error?.message || 'Unexpected network error'
    return Promise.reject(new ApiError(message, status, error?.code))
  },
)

export const mediaUrl = (url?: string | null) => {
  if (!url) return ''
  if (url.startsWith('http://') || url.startsWith('https://')) return url
  return url.startsWith('/') ? url : `/${url}`
}

export type PageResult<T> = { items: T[]; total: number; page: number; page_size: number; categories?: string[] }
export type ContentItem = { id: number; title?: string; title_ar?: string; name?: string; role?: string; status?: string; created_at?: string; category?: string; [key: string]: unknown }
export type PublicItem = {
  id: number
  slug: string
  title?: string
  title_ar?: string
  name?: string
  name_ar?: string
  excerpt?: string
  excerpt_ar?: string
  description?: string
  description_ar?: string
  abstract?: string
  abstract_ar?: string
  category?: string
  cover_media?: string | null
  technologies?: string[]
  tags?: string[]
  [key: string]: unknown
}
