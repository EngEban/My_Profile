import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'

type Lead = { id: number; session_id: number; name: string; contact: string; request_type: string;
  description: string; timeline: string; priority: string; fit: string; seriousness: string;
  status: string; draft_reply: string; created_at?: string }
type Session = { id: number; language: string; mode: string; created_at?: string }

const STATUSES = ['new', 'reviewing', 'waiting_client', 'accepted', 'rejected', 'deferred']

export default function AgentPage() {
  const [leads, setLeads] = useState<Lead[]>([])
  const [sessions, setSessions] = useState<Session[]>([])
  const [reply, setReply] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const [l, s] = await Promise.all([api.get('/admin/agent/leads'), api.get('/admin/agent/sessions')])
      setLeads(l.data.items || []); setSessions(s.data.items || [])
    } catch { setError('Could not load agent data.') }
  }, [])
  useEffect(() => { void load() }, [load])

  const setStatus = async (lead: Lead, status: string) => {
    await api.patch(`/admin/agent/leads/${lead.id}`, { status }); void load()
  }
  const takeover = async (sessionId: number) => {
    await api.post(`/admin/agent/sessions/${sessionId}/takeover`); void load()
  }
  const sendReply = async (sessionId: number) => {
    if (!reply.trim()) return
    await api.post(`/admin/agent/sessions/${sessionId}/reply`, { content: reply }); setReply(''); void load()
  }

  return <div>
    <h1>Profile agent</h1>
    <p className="muted">Classified requests recorded by the AI assistant. It never promises a price, date, or acceptance — the final decision is yours.</p>
    {error && <p role="alert">{error}</p>}
    <h2>Leads ({leads.length})</h2>
    {leads.length === 0 && <p className="muted">No leads yet.</p>}
    {leads.map(lead => <article key={lead.id} className="agent-lead-card">
      <header><strong>{lead.name || 'Visitor'}</strong> · {lead.contact} · {lead.request_type}</header>
      <p>{lead.description}</p>
      <p className="muted">Timeline: {lead.timeline || '—'} · Priority: {lead.priority} · Fit: {lead.fit} · Seriousness: {lead.seriousness}</p>
      <p className="muted">Draft reply (never auto-sent): {lead.draft_reply}</p>
      <label>Status <select value={lead.status} onChange={e => void setStatus(lead, e.target.value)}>
        {STATUSES.map(s => <option key={s} value={s}>{s}</option>)}
      </select></label>
      <button type="button" onClick={() => void takeover(lead.session_id)}>Take over conversation</button>
    </article>)}
    <h2>Recent sessions</h2>
    {sessions.map(s => <div key={s.id} className="agent-session-row">
      <span>#{s.id} · {s.language} · {s.mode}</span>
      <input value={reply} onChange={e => setReply(e.target.value)} placeholder="Reply as yourself…" aria-label="Owner reply" />
      <button type="button" onClick={() => void sendReply(s.id)}>Send &amp; take over</button>
    </div>)}
  </div>
}
