import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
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
  return admin ? children : <Navigate to="/admin/login" replace state={{ from: location.pathname }} />
}

export default function App() {
  return <Suspense fallback={<RouteFallback />}><Routes>
    <Route path="/admin/login" element={<LoginPage />} />
    <Route path="/admin" element={<Protected><AdminLayout /></Protected>}>
      <Route index element={<DashboardPage />} />
      <Route path="projects" element={<ResourcePage resource="projects" />} />
      <Route path="research" element={<ResourcePage resource="research" />} />
      <Route path="articles" element={<ResourcePage resource="articles" />} />
      <Route path="skills" element={<ResourcePage resource="skills" />} />
      <Route path="experiences" element={<ResourcePage resource="experiences" />} />
      <Route path="education" element={<ResourcePage resource="education" />} />
      <Route path="certifications" element={<ResourcePage resource="certifications" />} />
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
      <Route path="projects" element={<PublicCollection kind="projects" />} />
      <Route path="projects/:slug" element={<PublicDetail kind="projects" />} />
      <Route path="research" element={<PublicCollection kind="research" />} />
      <Route path="research/:slug" element={<PublicDetail kind="research" />} />
      <Route path="blog" element={<PublicCollection kind="articles" />} />
      <Route path="blog/:slug" element={<PublicDetail kind="articles" />} />
      <Route path="skills" element={<PublicSkills />} />
      <Route path="contact" element={<PublicContact />} />
      <Route path="pages/:slug" element={<PublicCustomPage />} />
      <Route path="*" element={<NotFound />} />
    </Route>
  </Routes></Suspense>
}
