import axios from 'axios'
import { QueryClient } from '@tanstack/react-query'
import type { ContentRecordResponse } from './generated'

export type FieldErrors = Record<string, string>

export class ApiError extends Error {
  status?: number
  code?: string
  fieldErrors: FieldErrors
  constructor(message: string, status?: number, code?: string, fieldErrors: FieldErrors = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.fieldErrors = fieldErrors
  }
}

/** Field-level messages from an ApiError (422), keyed by payload field name. */
export const fieldErrorsFromError = (err: unknown): FieldErrors =>
  err instanceof ApiError ? err.fieldErrors : {}

type ValidationItem = { loc?: unknown[]; msg?: string; type?: string }

const validationMessage = (item: ValidationItem, ar: boolean): string => {
  const msg = item.msg || ''
  if (!ar) return msg || 'Invalid value'
  if (item.type === 'missing' || /field required/i.test(msg)) return 'هذا الحقل مطلوب.'
  if (/too long|at most/i.test(msg)) return 'القيمة أطول من الحد المسموح.'
  if (/too short|at least/i.test(msg)) return 'القيمة أقصر من الحد المطلوب.'
  if (/valid email/i.test(msg)) return 'أدخل بريداً إلكترونياً صحيحاً.'
  if (/valid url|absolute http/i.test(msg)) return 'أدخل رابطاً صحيحاً يبدأ بـ http أو https.'
  if (/greater than or equal|less than or equal|valid integer|valid number/i.test(msg)) return 'أدخل رقماً ضمن النطاق المسموح.'
  if (/pattern|match/i.test(msg)) return 'القيمة لا تطابق الصيغة المطلوبة.'
  return msg ? `قيمة غير صحيحة: ${msg}` : 'قيمة غير صحيحة.'
}

/** Turn a FastAPI 422 detail array into { field: message } in both languages. */
export const parseFieldErrors = (detail: unknown, ar: boolean): FieldErrors => {
  if (!Array.isArray(detail)) return {}
  const errors: FieldErrors = {}
  for (const raw of detail as ValidationItem[]) {
    const loc = Array.isArray(raw?.loc) ? raw.loc.filter(part => part !== 'body' && part !== 'query') : []
    const field = loc.length ? String(loc[loc.length - 1]) : '_form'
    if (!errors[field]) errors[field] = validationMessage(raw, ar)
  }
  return errors
}

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  withCredentials: true,
  headers: { 'Content-Type': 'application/json', 'X-CSRF-Protection': '1' },
  timeout: 15000,
})

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 5 * 60_000,
      refetchOnWindowFocus: false,
      retry: (failureCount, error) => {
        if (error instanceof ApiError && error.status && error.status < 500) return false
        return failureCount < 2
      },
    },
    mutations: { retry: false },
  },
})

/**
 * Drop every cached admin response and the cached admin identity, so admin
 * data does not linger in memory on a shared device after logout or a 401.
 * Public queries (['api', 'public', …]) are kept, so public pages keep
 * working without a refetch flash. Keys must match queryKeys in query.ts
 * (admin resources live under ['api', 'admin', …], authMe is
 * ['api', 'auth', 'me']); the auth entry is nulled rather than removed so
 * the mounted AuthProvider does not immediately refetch /auth/me.
 */
export const clearAdminQueryCache = () => {
  void queryClient.cancelQueries({ queryKey: ['api', 'admin'] })
  queryClient.removeQueries({ queryKey: ['api', 'admin'] })
  queryClient.setQueryData(['api', 'auth', 'me'], null)
}

api.interceptors.response.use(
  (response) => {
    const method = response.config.method?.toLowerCase()
    const url = response.config.url || ''
    if (method && method !== 'get' && !url.startsWith('/public/agent/')) {
      void queryClient.invalidateQueries({ queryKey: ['api'] })
    }
    return response
  },
  (error) => {
    const status = error?.response?.status as number | undefined
    const detail = error?.response?.data?.detail
    const url = error?.config?.url || ''
    if (status === 401 && (url.startsWith('/admin/') || url === '/auth/me')) {
      // Session is gone: cached admin data must not outlive it.
      clearAdminQueryCache()
    }
    if (status === 401 && window.location.pathname.startsWith('/admin')) {
      window.dispatchEvent(new CustomEvent('portfolio:unauthorized'))
    }
    const ar = window.location.pathname.startsWith('/ar')
    const fieldErrors = status === 422 ? parseFieldErrors(detail, ar) : {}
    const fieldSummary = Object.entries(fieldErrors)
      .map(([field, text]) => field === '_form' ? text : `${field}: ${text}`).join(' · ')
    const message = status === 429
      ? (ar ? 'طلبات كثيرة جداً. انتظر قليلاً ثم حاول مرة أخرى.' : 'Too many requests. Please wait a little and try again.')
      : fieldSummary
      ? fieldSummary
      : typeof detail === 'string' && !ar
      ? detail
      : status === 404 ? (ar ? 'المحتوى المطلوب غير موجود.' : 'The requested content was not found.')
      : status && status >= 500 ? (ar ? 'تعذر إكمال الطلب. حاول مرة أخرى.' : 'The server could not complete the request. Please try again.')
      : error?.code === 'ECONNABORTED' ? (ar ? 'انتهت مهلة الطلب. حاول مرة أخرى.' : 'The request timed out. Please try again.')
      : !error?.response ? (ar ? 'تعذر الاتصال. تحقق من الإنترنت وحاول مرة أخرى.' : 'Unable to connect. Check your internet or server connection and retry.')
      : error?.message || 'Unexpected network error'
    return Promise.reject(new ApiError(message, status, error?.code, fieldErrors))
  },
)

export const mediaUrl = (url?: string | null) => {
  if (!url) return ''
  if (url.startsWith('http://') || url.startsWith('https://')) return url
  return url.startsWith('/') ? url : `/${url}`
}

export type ContentItem = ContentRecordResponse & { id: number }
export type PublicItem = ContentRecordResponse & {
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

/** Defence in depth: only render safe link schemes from CMS content. */
export const safeHref = (url?: string | null): string => {
  if (!url) return '#'
  const value = url.trim()
  if (value.startsWith('/') && !value.startsWith('//')) return value
  try {
    const parsed = new URL(value)
    return ['http:', 'https:', 'mailto:', 'tel:'].includes(parsed.protocol) ? value : '#'
  } catch {
    return '#'
  }
}

export const isAbortError = (err: unknown): boolean =>
  Boolean(err && typeof err === 'object' && (err as { code?: string }).code === 'ERR_CANCELED')
