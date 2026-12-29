import { lazy, Suspense, useEffect, useRef } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigationType } from 'react-router-dom'
import { useAuth } from './auth/AuthContext'
import PublicLayout from './layouts/PublicLayout'

const AdminLayout = lazy(() => import('./layouts/AdminLayout'))
const LoginPage = lazy(() => import('./pages/LoginPage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const ResourcePage = lazy(() => import('./pages/ResourcePage'))
const ProfilePage = lazy(() => import('./pages/ProfilePage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const MediaPage = lazy(() => import('./pages/MediaPage'))
const MessagesPage = lazy(() => import('./pages/MessagesPage'))
const PublicHome = lazy(() => import('./pages/public/PublicHome'))
const PublicAbout = lazy(() => import('./pages/public/PublicAbout'))
const PublicCollection = lazy(() => import('./pages/public/PublicCollection'))
const PublicDetail = lazy(() => import('./pages/public/PublicDetail'))
const PublicContact = lazy(() => import('./pages/public/PublicContact'))
const PublicSkills = lazy(() => import('./pages/public/PublicSkills'))
const PublicCustomPage = lazy(() => import('./pages/public/PublicCustomPage'))
const PagesPage = lazy(() => import('./pages/PagesPage'))
const AgentPage = lazy(() => import('./pages/AgentPage'))
const NotFound = lazy(() => import('./pages/NotFound'))

function RouteFallback() {
  return <div className="route-loading" role="status" aria-live="polite"><span className="spinner" /> Loading page…</div>
}

function Protected({ children }: { children: JSX.Element }) {
  const { admin, loading } = useAuth()
  const location = useLocation()
  if (loading) return <RouteFallback />
  return admin ? children : <Navigate to="/admin/login" replace state={{ from: `${location.pathname}${location.search}` }} />
}

/**
 * Scroll restoration: new navigations start at the top (a footer link must
 * not open the next page at the bottom); back/forward (POP) restores the
 * position saved for that history entry.
 */
function ScrollRestoration() {
  const location = useLocation()
  const navigationType = useNavigationType()
  const positions = useRef(new Map<string, number>())
  useEffect(() => {
    if ('scrollRestoration' in window.history) window.history.scrollRestoration = 'manual'
  }, [])
  useEffect(() => {
    const key = location.key
    if (location.hash) {
      document.querySelector(location.hash)?.scrollIntoView()
    } else if (navigationType === 'POP') {
      window.scrollTo(0, positions.current.get(key) || 0)
    } else {
      window.scrollTo(0, 0)
    }
    const save = () => positions.current.set(key, window.scrollY)
    window.addEventListener('scroll', save, { passive: true })
    return () => { save(); window.removeEventListener('scroll', save) }
  }, [location.key, location.hash, navigationType])
  return null
}

export default function App() {
  return <><ScrollRestoration /><Suspense fallback={<RouteFallback />}><Routes>
    <Route path="/admin/login" element={<LoginPage />} />
    <Route path="/admin" element={<Protected><AdminLayout /></Protected>}>
      <Route index element={<DashboardPage />} />
      <Route path="projects" element={<ResourcePage key="projects" resource="projects" />} />
      <Route path="research" element={<ResourcePage key="research" resource="research" />} />
      <Route path="articles" element={<ResourcePage key="articles" resource="articles" />} />
      <Route path="skills" element={<ResourcePage key="skills" resource="skills" />} />
      <Route path="experiences" element={<ResourcePage key="experiences" resource="experiences" />} />
      <Route path="education" element={<ResourcePage key="education" resource="education" />} />
      <Route path="certifications" element={<ResourcePage key="certifications" resource="certifications" />} />
      <Route path="profile" element={<ProfilePage />} />
      <Route path="media" element={<MediaPage />} />
      <Route path="messages" element={<MessagesPage />} />
      <Route path="settings" element={<SettingsPage />} />
      <Route path="pages" element={<PagesPage />} />
      <Route path="agent" element={<AgentPage />} />
    </Route>
    <Route path="/:lang?" element={<PublicLayout />}>
      <Route index element={<PublicHome />} />
      <Route path="about" element={<PublicAbout />} />
      <Route path="projects" element={<PublicCollection key="projects" kind="projects" />} />
      <Route path="projects/:slug" element={<PublicDetail key="projects" kind="projects" />} />
      <Route path="research" element={<PublicCollection key="research" kind="research" />} />
      <Route path="research/:slug" element={<PublicDetail key="research" kind="research" />} />
      <Route path="blog" element={<PublicCollection key="articles" kind="articles" />} />
      <Route path="blog/:slug" element={<PublicDetail key="articles" kind="articles" />} />
      <Route path="skills" element={<PublicSkills />} />
      <Route path="contact" element={<PublicContact />} />
      <Route path="pages/:slug" element={<PublicCustomPage />} />
      <Route path="*" element={<NotFound />} />
    </Route>
  </Routes></Suspense></>
}
