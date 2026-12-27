import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from '../api/client'

type Admin = { id: number; email: string }
type AuthContextType = { admin: Admin | null; loading: boolean; login: (email: string, password: string, totpCode?: string) => Promise<void>; logout: () => Promise<void> }
const AuthContext = createContext<AuthContextType | undefined>(undefined)
const FLAG = 'portfolio-admin-session'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [admin, setAdmin] = useState<Admin | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    const onUnauthorized = () => { setAdmin(null); localStorage.removeItem(FLAG) }
    window.addEventListener('portfolio:unauthorized', onUnauthorized)
    // Avoid a 401 probe for every public visitor: only check on admin routes
    // or when this browser previously signed in (for the footer Admin link).
    if (!window.location.pathname.startsWith('/admin') && localStorage.getItem(FLAG) !== '1') {
      setLoading(false)
    } else {
      api.get('/auth/me').then(({ data }) => setAdmin(data)).catch(() => { setAdmin(null); localStorage.removeItem(FLAG) }).finally(() => setLoading(false))
    }
    return () => window.removeEventListener('portfolio:unauthorized', onUnauthorized)
  }, [])
  const value = useMemo<AuthContextType>(() => ({
    admin, loading,
    login: async (email, password, totpCode) => { const { data } = await api.post('/auth/login', { email, password, totp_code: totpCode || undefined }); localStorage.setItem(FLAG, '1'); setAdmin(data.admin) },
    logout: async () => { try { await api.post('/auth/logout') } finally { localStorage.removeItem(FLAG); setAdmin(null) } },
  }), [admin, loading])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider')
  return context
}
