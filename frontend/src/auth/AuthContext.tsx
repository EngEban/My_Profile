import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { useLocation } from 'react-router-dom'
import type { ReactNode } from 'react'
import { api, clearAdminQueryCache } from '../api/client'
import type { AdminMeResponse, LoginResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'

type Admin = AdminMeResponse
type AuthContextType = { admin: Admin | null; loading: boolean; login: (email: string, password: string, totpCode?: string) => Promise<void>; logout: () => Promise<void> }
const AuthContext = createContext<AuthContextType | undefined>(undefined)
const FLAG = 'portfolio-admin-session'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [admin, setAdmin] = useState<Admin | null>(null)
  // Reactive to routing: navigating into /admin (e.g. from a public page
  // without the session flag) must start the /auth/me probe, not reuse the
  // pathname captured at first mount.
  const { pathname } = useLocation()
  const shouldProbe = pathname.startsWith('/admin') || localStorage.getItem(FLAG) === '1'
  const meQuery = useApiQuery<AdminMeResponse>(queryKeys.authMe, '/auth/me', { enabled: shouldProbe, staleTime: 15_000 })
  const loading = shouldProbe && meQuery.isPending
  useEffect(() => {
    const onUnauthorized = () => { clearAdminQueryCache(); setAdmin(null); localStorage.removeItem(FLAG) }
    window.addEventListener('portfolio:unauthorized', onUnauthorized)
    return () => window.removeEventListener('portfolio:unauthorized', onUnauthorized)
  }, [])
  useEffect(() => {
    if (meQuery.data) setAdmin(meQuery.data)
    if (meQuery.isError) { setAdmin(null); localStorage.removeItem(FLAG) }
  }, [meQuery.data, meQuery.isError])
  const value = useMemo<AuthContextType>(() => ({
    admin, loading,
    login: async (email, password, totpCode) => { const { data } = await api.post<LoginResponse>('/auth/login', { email, password, totp_code: totpCode || undefined }); localStorage.setItem(FLAG, '1'); setAdmin(data.admin) },
    logout: async () => { try { await api.post('/auth/logout') } finally { clearAdminQueryCache(); localStorage.removeItem(FLAG); setAdmin(null) } },
  }), [admin, loading])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider')
  return context
}
