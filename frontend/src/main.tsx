import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import App from './App'
import AppErrorBoundary from './components/AppErrorBoundary'
import './styles/index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <AppErrorBoundary><AuthProvider><App /></AuthProvider></AppErrorBoundary>
    </BrowserRouter>
  </React.StrictMode>,
)
