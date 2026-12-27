import { Link, useLocation } from 'react-router-dom'
export default function NotFound() {
  const { pathname } = useLocation()
  const ar = pathname.startsWith('/ar')
  return <div className="not-found"><span>404</span><h1>{ar ? 'الصفحة غير موجودة' : 'Page not found'}</h1><p>{ar ? 'الصفحة التي تبحث عنها غير موجودة.' : 'The page you are looking for does not exist.'}</p><Link to={ar ? '/ar' : '/en'} className="button button-dark">{ar ? 'العودة إلى الرئيسية' : 'Return home'}</Link></div>
}
