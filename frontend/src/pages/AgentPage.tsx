import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'

type Lead = { id: number; session_id: number; name: string; contact: string; request_type: string;
  description: string; timeline: string; priority: string; fit: string; seriousness: string;
  status: string; draft_reply: string; created_at?: string }
type Msg = { id: number; role: string; content: string; channel: string; created_at?: string }
type Session = { id: number; language: string; mode: string; created_at?: string; updated_at?: string;
  unread_count: number; last_message: Msg | null }

const STATUSES = ['new', 'reviewing', 'waiting_client', 'accepted', 'rejected', 'deferred']

export default function AgentPage() {
  const [leads, setLeads] = useState<Lead[]>([])
  const [sessions, setSessions] = useState<Session[]>([])
  const [drafts, setDrafts] = useState<Record<number, string>>({})
  const [selected, setSelected] = useState<number | null>(null)
  const [transcript, setTranscript] = useState<Msg[]>([])
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const [l, s] = await Promise.all([api.get('/admin/agent/leads'), api.get('/admin/agent/sessions')])
      setLeads(l.data.items || []); setSessions(s.data.items || [])
    } catch { setError('Could not load agent data.') }
  }, [])
  useEffect(() => { void load() }, [load])

  const act = async (label: string, fn: () => Promise<unknown>) => {
    setError('')
    try { await fn(); await load() }
    catch (e) { setError(`${label} failed: ${e instanceof Error ? e.message : 'unknown error'}`) }
  }

  const openTranscript = (sessionId: number) => act('Load conversation', async () => {
    const { data } = await api.get(`/admin/agent/sessions/${sessionId}/messages`)
    setSelected(sessionId)
    setTranscript(data.items || [])
  })

  const setStatus = (lead: Lead, status: string) =>
    act('Update lead status', () => api.patch(`/admin/agent/leads/${lead.id}`, { status }))
  const takeover = (sessionId: number) =>
    act('Take over', async () => {
      await api.post(`/admin/agent/sessions/${sessionId}/takeover`)
      await openTranscript(sessionId)
    })
  const release = (sessionId: number) =>
    act('Release to agent', async () => {
      await api.post(`/admin/agent/sessions/${sessionId}/release`)
      if (selected === sessionId) await openTranscript(sessionId)
    })
  const close = (sessionId: number) =>
    act('Close conversation', async () => {
      await api.post(`/admin/agent/sessions/${sessionId}/close`)
      if (selected === sessionId) await openTranscript(sessionId)
    })
  const sendReply = (sessionId: number) => {
    const content = (drafts[sessionId] || '').trim()
    if (!content) return
    void act('Send reply', async () => {
      await api.post(`/admin/agent/sessions/${sessionId}/reply`, { content })
      setDrafts(d => ({ ...d, [sessionId]: '' }))
      await openTranscript(sessionId)
    })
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
      <button type="button" onClick={() => void openTranscript(lead.session_id)}>Read conversation</button>
      <button type="button" onClick={() => void takeover(lead.session_id)}>Take over conversation</button>
    </article>)}
    <h2>Recent sessions</h2>
    {sessions.map(s => <div key={s.id} className="agent-session-row">
      <span>#{s.id} · {s.language} · {s.mode}
        {s.unread_count > 0 && <strong> · {s.unread_count} unread</strong>}
        {s.last_message && <span className="muted"> — {s.last_message.role}: {s.last_message.content.slice(0, 80)}</span>}
      </span>
      <button type="button" onClick={() => void openTranscript(s.id)}>Read</button>
      {s.mode !== 'closed' && <>
        <input value={drafts[s.id] || ''} onChange={e => setDrafts(d => ({ ...d, [s.id]: e.target.value }))}
          placeholder="Reply as yourself…" aria-label={`Owner reply to session ${s.id}`} />
        <button type="button" onClick={() => sendReply(s.id)}>Send &amp; take over</button>
        {s.mode === 'owner'
          ? <button type="button" onClick={() => void release(s.id)}>Release to agent</button>
          : <button type="button" onClick={() => void takeover(s.id)}>Take over</button>}
        <button type="button" onClick={() => void close(s.id)}>Close</button>
      </>}
    </div>)}
    {selected !== null && <section aria-label={`Conversation ${selected}`}>
      <h2>Conversation #{selected}</h2>
      {transcript.length === 0 && <p className="muted">No messages.</p>}
      {transcript.map(m => <p key={m.id}><strong>{m.role}:</strong> {m.content}</p>)}
    </section>}
  </div>
}
