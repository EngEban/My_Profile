import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from './auth/AuthContext'
import { queryClient } from './api/query'
import App from './App'
import AppErrorBoundary from './components/AppErrorBoundary'
import './styles/index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <QueryClientProvider client={queryClient}><AppErrorBoundary><AuthProvider><App /></AuthProvider></AppErrorBoundary></QueryClientProvider>
    </BrowserRouter>
  </React.StrictMode>,
)
