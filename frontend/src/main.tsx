import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from './auth/AuthContext'
import { queryClient } from './api/query'
import App from './App'
import AppErrorBoundary from './components/AppErrorBoundary'
// Self-hosted fonts (no Google Fonts requests; see nginx CSP).
// Public identity families:
import '@fontsource/fraunces/300.css'
import '@fontsource/fraunces/300-italic.css'
import '@fontsource/el-messiri/500.css'
import '@fontsource/alexandria/300.css'
import '@fontsource/alexandria/500.css'
// Existing admin families, unchanged visually:
import '@fontsource/dm-sans/400.css'
import '@fontsource/dm-sans/500.css'
import '@fontsource/dm-sans/600.css'
import '@fontsource/dm-sans/700.css'
import '@fontsource/manrope/400.css'
import '@fontsource/manrope/500.css'
import '@fontsource/manrope/600.css'
import '@fontsource/manrope/700.css'
import '@fontsource/manrope/800.css'
import '@fontsource/noto-sans-arabic/400.css'
import '@fontsource/noto-sans-arabic/500.css'
import '@fontsource/noto-sans-arabic/600.css'
import '@fontsource/noto-sans-arabic/700.css'
import '@fontsource/noto-sans-arabic/800.css'
import './styles/index.css'
import './styles/identity.css'
import './styles/admin.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <QueryClientProvider client={queryClient}><AppErrorBoundary><AuthProvider><App /></AuthProvider></AppErrorBoundary></QueryClientProvider>
    </BrowserRouter>
  </React.StrictMode>,
)
