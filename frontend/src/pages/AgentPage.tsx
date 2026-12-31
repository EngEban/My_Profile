import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { AgentLeadPageResponse, AgentLeadRecord, AgentMessageRecord, AgentSessionsResponse, AgentTranscriptResponse, AgentTransitionResponse } from '../api/generated'
import { getData, queryKeys, useApiQuery } from '../api/query'
import { KnowledgeTab, NotificationsTab, ProvidersTab, RevisionsTab, RulesTab } from './AgentControl'
import ConfirmDialog from '../components/ConfirmDialog'

type Lead = AgentLeadRecord
type Msg = AgentMessageRecord

const STATUSES = ['new', 'reviewing', 'waiting_client', 'accepted', 'rejected', 'deferred']

const TABS = [
  ['decisions', 'Decisions'],
  ['knowledge', 'Knowledge'],
  ['rules', 'Rules & limits'],
  ['providers', 'Providers'],
  ['notifications', 'Notifications'],
  ['revisions', 'Change history'],
] as const

export default function AgentPage() {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>('decisions')
  const [drafts, setDrafts] = useState<Record<number, string>>({})
  const [selected, setSelected] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [leadPage, setLeadPage] = useState(1)
  const [sessionPage, setSessionPage] = useState(1)
  const [visible, setVisible] = useState(() => document.visibilityState === 'visible')
  const [extraTranscript, setExtraTranscript] = useState<Msg[]>([])
  const [extraNextAfterId, setExtraNextAfterId] = useState<number | null>(null)
  const [extraHasMore, setExtraHasMore] = useState<boolean | null>(null)
  const [pendingClose, setPendingClose] = useState<number | null>(null)
  const leadPageSize = 20
  const sessionPageSize = 100
  useEffect(() => {
    const onVisibility = () => setVisible(document.visibilityState === 'visible')
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [])

  const leadsQuery = useApiQuery<AgentLeadPageResponse>(queryKeys.agentLeads(leadPage), '/admin/agent/leads', { params: { page: leadPage, page_size: leadPageSize }, enabled: tab === 'decisions', staleTime: 10_000, placeholderData: previous => previous, refetchInterval: () => document.visibilityState === 'visible' ? 8000 : false })
  const sessionsQuery = useApiQuery<AgentSessionsResponse>(queryKeys.agentSessions(sessionPage), '/admin/agent/sessions', { params: { page: sessionPage, page_size: sessionPageSize }, enabled: tab === 'decisions', staleTime: 10_000, placeholderData: previous => previous, refetchInterval: () => document.visibilityState === 'visible' ? 8000 : false })
  const transcriptQuery = useApiQuery<AgentTranscriptResponse>(queryKeys.agentTranscript(selected), selected ? `/admin/agent/sessions/${selected}/messages` : '/admin/agent/sessions/0/messages', { params: { limit: 100, mark_read: visible }, enabled: selected !== null && visible, staleTime: 5_000, refetchInterval: () => document.visibilityState === 'visible' ? 4000 : false })
  const leads = (leadsQuery.data?.items || []) as Lead[]
  const leadTotal = leadsQuery.data?.total || 0
  const sessions = sessionsQuery.data?.items || []
  const transcriptById = new Map<number, Msg>()
  for (const message of [...(transcriptQuery.data?.items || []), ...extraTranscript]) transcriptById.set(message.id, message)
  const transcript = [...transcriptById.values()].sort((a, b) => a.id - b.id)
  const sessionTotal = sessionsQuery.data?.total || 0
  const transcriptHasMore = extraHasMore ?? transcriptQuery.data?.has_more ?? false
  const transcriptNextAfterId = extraNextAfterId ?? transcriptQuery.data?.next_after_id ?? 0
  const load = () => Promise.all([leadsQuery.refetch(), sessionsQuery.refetch(), ...(selected !== null ? [transcriptQuery.refetch()] : [])])
  const act = async (label: string, fn: () => Promise<unknown>) => {
    setError('')
    try { await fn(); await load() }
    catch (e) { setError(`${label} failed: ${e instanceof Error ? e.message : 'unknown error'}`) }
  }

  const openTranscript = async (sessionId: number) => {
    setExtraTranscript([]); setExtraNextAfterId(null); setExtraHasMore(null); setSelected(sessionId)
  }
  const [loadingMore, setLoadingMore] = useState(false)
  const loadMoreTranscript = async () => {
    if (selected === null || !transcriptHasMore || loadingMore) return
    setLoadingMore(true); setError('')
    try {
      const data = await getData<AgentTranscriptResponse>(`/admin/agent/sessions/${selected}/messages`, { after_id: transcriptNextAfterId, limit: 100, mark_read: document.visibilityState === 'visible' })
      setExtraTranscript(current => [...current, ...(data.items || [])])
      setExtraNextAfterId(data.next_after_id); setExtraHasMore(data.has_more)
    } catch (e) {
      setError(`Load more messages failed: ${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setLoadingMore(false) }
  }

  const setStatus = (lead: Lead, status: string) =>
    act('Update lead status', () => api.patch<AgentLeadRecord>(`/admin/agent/leads/${lead.id}`, { status }))
  const takeover = (sessionId: number) =>
    act('Take over', async () => {
      await api.post<AgentTransitionResponse>(`/admin/agent/sessions/${sessionId}/takeover`)
      await openTranscript(sessionId)
    })
  const release = (sessionId: number) =>
    act('Release to agent', async () => {
      await api.post<AgentTransitionResponse>(`/admin/agent/sessions/${sessionId}/release`)
      if (selected === sessionId) await openTranscript(sessionId)
    })
  const close = async () => {
    if (pendingClose === null) return
    const sessionId = pendingClose
    await act('Close conversation', async () => {
      await api.post<AgentTransitionResponse>(`/admin/agent/sessions/${sessionId}/close`)
      if (selected === sessionId) await openTranscript(sessionId)
    })
    setPendingClose(null)
  }
  const sendReply = (sessionId: number) => {
    const content = (drafts[sessionId] || '').trim()
    if (!content) return
    void act('Send reply', async () => {
      await api.post<AgentTransitionResponse>(`/admin/agent/sessions/${sessionId}/reply`, { content })
      setDrafts(d => ({ ...d, [sessionId]: '' }))
      await openTranscript(sessionId)
    })
  }

  return <div>
    <h1>Profile agent</h1>
    <p className="muted">Classified requests recorded by the AI assistant. It never promises a price, date, or acceptance — the final decision is yours.</p>
    <div role="tablist" aria-label="Agent control" className="agent-control-tabs">
      {TABS.map(([key, label]) => <button key={key} type="button" role="tab"
        aria-selected={tab === key} className={tab === key ? 'active' : ''}
        onClick={() => setTab(key)}>{label}</button>)}
    </div>
    {tab === 'knowledge' && <KnowledgeTab />}
    {tab === 'rules' && <RulesTab />}
    {tab === 'providers' && <ProvidersTab />}
    {tab === 'notifications' && <NotificationsTab />}
    {tab === 'revisions' && <RevisionsTab />}
    {tab === 'decisions' && <>
    {(error || leadsQuery.error || sessionsQuery.error) && <p role="alert">{error || `Could not load agent data: ${(leadsQuery.error || sessionsQuery.error) instanceof Error ? (leadsQuery.error || sessionsQuery.error)?.message : 'request failed'}`} <button type="button" onClick={() => void load()}>Retry</button></p>}
    <h2>Leads ({leadTotal})</h2>
    {leadsQuery.isPending ? <p className="muted" role="status">Loading leads…</p> : !leadsQuery.isError && leads.length === 0 && <p className="muted">No leads yet — a lead appears after a visitor completes intake and confirms; every conversation is listed under Recent sessions below.</p>}
    {leads.map(lead => <article key={lead.id} className="agent-lead-card">
      <header><strong>{lead.name || 'Visitor'}</strong> · {lead.contact} · {lead.request_type}</header>
      <p>{lead.description}</p>
      <p className="muted">Timeline: {lead.timeline || '—'} · Priority: {lead.priority} · Fit: {lead.fit} · Seriousness: {lead.seriousness}</p>
      <p className="muted">Draft reply (never auto-sent): {lead.draft_reply}</p>
      <label>Status <select value={lead.status} onChange={e => void setStatus(lead, e.target.value)}>
        {STATUSES.map(s => <option key={s} value={s}>{s}</option>)}
      </select></label>
      {lead.session_id !== null && lead.session_id !== undefined && <>
        <button type="button" onClick={() => void openTranscript(lead.session_id as number)}>Read conversation</button>
        <button type="button" onClick={() => void takeover(lead.session_id as number)}>Take over conversation</button>
      </>}
    </article>)}
    <div className="table-pagination"><span>Showing {leadTotal ? (leadPage - 1) * leadPageSize + 1 : 0}–{Math.min(leadPage * leadPageSize, leadTotal)} of {leadTotal}</span><div><button disabled={leadPage <= 1} onClick={() => setLeadPage(value => value - 1)}>Previous</button><span>Page {leadPage} of {Math.max(1, Math.ceil(leadTotal / leadPageSize))}</span><button disabled={leadPage >= Math.ceil(leadTotal / leadPageSize)} onClick={() => setLeadPage(value => value + 1)}>Next</button></div></div>
    <h2>Recent sessions</h2>
    {sessionsQuery.isPending && <p className="muted" role="status">Loading sessions…</p>}
    {!sessionsQuery.isPending && !sessionsQuery.isError && sessions.length === 0 && <p className="muted">No sessions yet.</p>}
    {sessions.map(s => <div key={s.id} className="agent-session-row">
      <span>#{s.id} · {s.language} · {s.mode}
        {(s.unread_count || 0) > 0 && <strong> · {s.unread_count} unread</strong>}
        {s.last_message && <span className="muted"> — {s.last_message.role}: {s.last_message.content.slice(0, 80)}</span>}
      </span>
      <button type="button" onClick={() => void openTranscript(s.id)}>Read</button>
      {s.mode !== 'closed' && <>
        <input value={drafts[s.id] || ''} onChange={e => setDrafts(d => ({ ...d, [s.id]: e.target.value }))}
          onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); sendReply(s.id) } }}
          placeholder="Reply as yourself… (Enter sends)" aria-label={`Owner reply to session ${s.id}`} />
        <button type="button" onClick={() => sendReply(s.id)}>Send &amp; take over</button>
        {s.mode === 'owner'
          ? <button type="button" onClick={() => void release(s.id)}>Release to agent</button>
          : <button type="button" onClick={() => void takeover(s.id)}>Take over</button>}
        <button type="button" onClick={() => setPendingClose(s.id)}>Close</button>
      </>}
    </div>)}
    <div className="table-pagination"><span>Showing {sessionTotal ? (sessionPage - 1) * sessionPageSize + 1 : 0}–{Math.min(sessionPage * sessionPageSize, sessionTotal)} of {sessionTotal}</span><div><button disabled={sessionPage <= 1} onClick={() => setSessionPage(value => value - 1)}>Previous</button><span>Page {sessionPage} of {Math.max(1, Math.ceil(sessionTotal / sessionPageSize))}</span><button disabled={sessionPage >= Math.ceil(sessionTotal / sessionPageSize)} onClick={() => setSessionPage(value => value + 1)}>Next</button></div></div>
    {selected !== null && <section className="agent-transcript" aria-label={`Conversation ${selected}`} aria-busy={transcriptQuery.isFetching}>
      <h2>Conversation #{selected}</h2>
      {transcriptQuery.isPending ? <p className="muted" role="status">Loading conversation…</p>
        : transcriptQuery.isError ? <p role="alert">Could not load this conversation. <button type="button" onClick={() => void transcriptQuery.refetch()}>Retry</button></p>
        : transcript.length === 0 && <p className="muted">No messages.</p>}
      {transcript.map(m => <p key={m.id}><strong>{m.role}:</strong> {m.content}</p>)}
      {transcriptHasMore && <button type="button" disabled={loadingMore} onClick={() => void loadMoreTranscript()}>{loadingMore ? 'Loading…' : 'Load more messages'}</button>}
    </section>}</>}
    <ConfirmDialog open={pendingClose !== null} title="Close conversation" confirmLabel="Close conversation" message={pendingClose !== null ? `Close conversation #${pendingClose}? The visitor will need to start a new chat.` : ''} onCancel={() => setPendingClose(null)} onConfirm={() => void close()} />
  </div>
}
