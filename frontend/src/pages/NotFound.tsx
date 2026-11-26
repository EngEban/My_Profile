import { Link } from 'react-router-dom'
export default function NotFound() { return <div className="not-found"><span>404</span><h1>Page not found</h1><p>The page you are looking for does not exist.</p><Link to="/" className="button button-dark">Return home</Link></div> }
