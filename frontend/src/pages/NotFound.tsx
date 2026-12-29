import { Link, useLocation } from 'react-router-dom'
import { useSeo } from '../hooks/useSeo'
import { useSite } from '../site/SiteContext'

export default function NotFound() {
  const { pathname } = useLocation()
  const { language } = useSite()
  const ar = language === 'ar' || pathname.startsWith('/ar')
  useSeo({
    title: ar ? 'الصفحة غير موجودة' : 'Page not found',
    description: ar ? 'الصفحة التي تبحث عنها غير موجودة.' : 'The page you are looking for does not exist.',
    noIndex: true,
  })
  return <div className="not-found public-container"><span>404</span><h1>{ar ? 'الصفحة غير موجودة' : 'Page not found'}</h1><p>{ar ? 'الصفحة التي تبحث عنها غير موجودة.' : 'The page you are looking for does not exist.'}</p><Link to={ar ? '/ar' : '/en'} className="button button-dark">{ar ? 'العودة إلى الرئيسية' : 'Return home'}</Link></div>
}
