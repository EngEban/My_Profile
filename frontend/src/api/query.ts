import { useQuery } from '@tanstack/react-query'
import type { QueryKey, UseQueryOptions } from '@tanstack/react-query'
import { api, ApiError, queryClient } from './client'

export { queryClient }

export type ApiParams = Record<string, string | number | boolean | undefined>

export const queryKeys = {
  all: ['api'] as const,
  authMe: ['api', 'auth', 'me'] as const,
  publicProfile: ['api', 'public', 'profile'] as const,
  publicSettings: ['api', 'public', 'settings'] as const,
  navigation: ['api', 'public', 'navigation'] as const,
  publicList: (kind: string, params: ApiParams = {}) => ['api', 'public', kind, params] as const,
  publicDetail: (kind: string, slug: string) => ['api', 'public', kind, slug] as const,
  admin: (resource: string, params: ApiParams = {}) => ['api', 'admin', resource, params] as const,
  dashboard: ['api', 'admin', 'dashboard'] as const,
  revisions: (entityType: string, entityId: number, page: number) =>
    ['api', 'admin', 'revisions', entityType, entityId, page] as const,
  agentLeads: (page: number) => ['api', 'admin', 'agent', 'leads', page] as const,
  agentSessions: (page: number) => ['api', 'admin', 'agent', 'sessions', page] as const,
  agentSessionsBadge: ['api', 'admin', 'agent', 'sessions', 'badge'] as const,
  agentTranscript: (sessionId: number | null) => ['api', 'admin', 'agent', 'transcript', sessionId] as const,
}

export async function getData<T>(url: string, params?: ApiParams, signal?: AbortSignal): Promise<T> {
  const { data } = await api.get<T>(url, { params, signal })
  return data
}

type ApiQueryOptions<T> = Omit<UseQueryOptions<T, ApiError, T, QueryKey>, 'queryKey' | 'queryFn'> & {
  params?: ApiParams
}

export function useApiQuery<T>(key: QueryKey, url: string, options: ApiQueryOptions<T> = {}) {
  const { params, ...queryOptions } = options
  return useQuery<T, ApiError, T, QueryKey>({
    ...queryOptions,
    queryKey: key,
    queryFn: ({ signal }) => getData<T>(url, params, signal),
  })
}

export const invalidateApiQueries = () => queryClient.invalidateQueries({ queryKey: queryKeys.all })
