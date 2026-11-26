import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from '../api/client'

type Admin = { id: number; email: string }
type AuthContextType = { admin: Admin | null; loading: boolean; login: (email: string, password: string) => Promise<void>; logout: () => Promise<void> }
const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [admin, setAdmin] = useState<Admin | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    api.get('/auth/me').then(({ data }) => setAdmin(data)).catch(() => setAdmin(null)).finally(() => setLoading(false))
  }, [])
  const value = useMemo<AuthContextType>(() => ({
    admin, loading,
    login: async (email, password) => { const { data } = await api.post('/auth/login', { email, password }); setAdmin(data.admin) },
    logout: async () => { await api.post('/auth/logout'); setAdmin(null) },
  }), [admin, loading])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider')
  return context
}
