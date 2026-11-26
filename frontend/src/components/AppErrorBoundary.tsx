import { Component, ErrorInfo, ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'

type Props = { children: ReactNode }
type State = { failed: boolean }

export default class AppErrorBoundary extends Component<Props, State> {
  state: State = { failed: false }
  static getDerivedStateFromError(): State { return { failed: true } }
  componentDidCatch(error: Error, info: ErrorInfo) {
    // Keep diagnostics in the developer console; never expose stack traces to visitors.
    console.error('Application rendering error', error, info.componentStack)
  }
  render() {
    if (this.state.failed) {
      return <main className="app-fatal-error" role="alert"><AlertTriangle size={26} /><h1>Something went wrong</h1><p>The page could not be displayed. Your saved content has not been changed.</p><button className="button button-primary" onClick={() => window.location.reload()}><RefreshCw size={15} /> Reload page</button></main>
    }
    return this.props.children
  }
}
