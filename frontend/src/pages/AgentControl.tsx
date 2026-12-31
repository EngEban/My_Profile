import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type {
  AgentSettingsResponse, NotificationSettingsResponse,
  ProviderListResponse, ProviderResponse, TestResultResponse,
} from '../api/generated'
import { useApiQuery } from '../api/query'
import ConfirmDialog from '../components/ConfirmDialog'

type KnowledgeItem = Record<string, unknown>
type Knowledge = {
  owner?: KnowledgeItem
  services?: KnowledgeItem[]
  approved_facts?: KnowledgeItem[]
  faq?: KnowledgeItem[]
  voice?: KnowledgeItem
  [key: string]: unknown
}

const text = (value: unknown) => (typeof value === 'string' ? value : '')
const keywordsText = (value: unknown) =>
  Array.isArray(value) ? value.map(String).join(', ') : ''
const parseKeywords = (value: string) =>
  value.split(',').map(part => part.trim()).filter(Boolean)

function QueryError({ error, retry }: { error: unknown; retry: () => void }) {
  const detail = error instanceof Error ? error.message : 'Request failed'
  return <div role="alert" className="agent-control-error">
    <p>Could not load this section: {detail}</p>
    <button type="button" onClick={retry}>Retry</button>
  </div>
}

function Notice({ message, error }: { message: string; error: string }) {
  if (error) return <p role="alert" className="agent-control-error">{error}</p>
  if (message) return <p role="status" className="agent-control-ok">{message}</p>
  return null
}

export function KnowledgeTab() {
  const query = useApiQuery<AgentSettingsResponse>(
    ['api', 'admin', 'agent', 'control', 'settings'],
    '/admin/agent/control/settings')
  const [draft, setDraft] = useState<AgentSettingsResponse | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { if (query.data && !draft) setDraft(query.data) }, [query.data, draft])
  if (query.isError && !draft) return <QueryError error={query.error} retry={() => void query.refetch()} />
  if (query.isPending || !draft) return <p role="status">Loading knowledge…</p>
  const knowledge = (draft.knowledge || {}) as Knowledge
  const setKnowledge = (next: Knowledge) =>
    setDraft({ ...draft, knowledge: next as Record<string, unknown> })
  const owner = knowledge.owner || {}
  const setOwner = (field: string, value: string) =>
    setKnowledge({ ...knowledge, owner: { ...owner, [field]: value } })

  const listEditor = (
    title: string, key: 'services' | 'approved_facts' | 'faq',
    fields: [string, string][],
  ) => {
    const items = knowledge[key] || []
    const update = (index: number, field: string, value: string) => {
      const next = items.map((item, i) => i === index
        ? { ...item, [field]: field === 'keywords' ? parseKeywords(value) : value }
        : item)
      setKnowledge({ ...knowledge, [key]: next })
    }
    return <fieldset className="agent-control-section">
      <legend>{title}</legend>
      {items.map((item, index) => <div key={index} className="agent-control-item">
        {fields.map(([field, label]) => <label key={field} className="field-block">
          {label}
          {field.includes('description') || field.includes('answer') || field === 'en' || field === 'ar'
            ? <textarea rows={3} value={text(item[field])}
                onChange={e => update(index, field, e.target.value)} />
            : <input value={field === 'keywords' ? keywordsText(item[field]) : text(item[field])}
                onChange={e => update(index, field, e.target.value)} />}
        </label>)}
        <button type="button" className="button button-danger"
          onClick={() => setKnowledge({ ...knowledge, [key]: items.filter((_, i) => i !== index) })}>
          Remove
        </button>
      </div>)}
      <button type="button" className="button button-secondary"
        onClick={() => setKnowledge({ ...knowledge, [key]: [...items, { id: `item-${items.length + 1}` }] })}>
        Add {title.slice(0, -1).toLowerCase()}
      </button>
    </fieldset>
  }

  const save = async () => {
    setError(''); setMessage('')
    try {
      const { data } = await api.put<AgentSettingsResponse>('/admin/agent/control/settings', draft)
      setDraft(data); setMessage('Knowledge saved. The agent uses it immediately.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Save failed') }
  }

  return <div>
    <Notice message={message} error={error} />
    <fieldset className="agent-control-section">
      <legend>Owner positioning</legend>
      <div className="profile-form-grid">
        <label className="field-block">Title (EN)
          <input value={text(owner.title_en)} onChange={e => setOwner('title_en', e.target.value)} /></label>
        <label className="field-block">Title (AR)
          <input dir="rtl" value={text(owner.title_ar)} onChange={e => setOwner('title_ar', e.target.value)} /></label>
        <label className="field-block field-wide">Positioning (EN)
          <textarea rows={3} value={text(owner.positioning_en)} onChange={e => setOwner('positioning_en', e.target.value)} /></label>
        <label className="field-block field-wide">Positioning (AR)
          <textarea dir="rtl" rows={3} value={text(owner.positioning_ar)} onChange={e => setOwner('positioning_ar', e.target.value)} /></label>
      </div>
    </fieldset>
    {listEditor('Services', 'services', [
      ['title_en', 'Title (EN)'], ['title_ar', 'Title (AR)'],
      ['description_en', 'Description (EN)'], ['description_ar', 'Description (AR)'],
      ['keywords', 'Keywords (comma separated)'],
    ])}
    {listEditor('Approved facts', 'approved_facts', [
      ['en', 'Fact (EN)'], ['ar', 'Fact (AR)'],
      ['keywords', 'Keywords (comma separated)'],
    ])}
    {listEditor('FAQs', 'faq', [
      ['question_en', 'Question (EN)'], ['question_ar', 'Question (AR)'],
      ['answer_en', 'Answer (EN)'], ['answer_ar', 'Answer (AR)'],
      ['keywords', 'Keywords (comma separated)'],
    ])}
    <fieldset className="agent-control-section">
      <legend>Extra instructions</legend>
      <p className="muted">Style and knowledge guidance only. Hard boundaries
        (no price, deadline, or acceptance promises) stay in code.</p>
      <div className="profile-form-grid">
        <label className="field-block">Extra instructions (EN)
          <textarea rows={4} value={draft.extra_instructions_en || ''}
            onChange={e => setDraft({ ...draft, extra_instructions_en: e.target.value })} /></label>
        <label className="field-block">Extra instructions (AR)
          <textarea dir="rtl" rows={4} value={draft.extra_instructions_ar || ''}
            onChange={e => setDraft({ ...draft, extra_instructions_ar: e.target.value })} /></label>
      </div>
    </fieldset>
    <button type="button" className="button button-primary" onClick={() => void save()}>
      Save knowledge
    </button>
  </div>
}

export function RulesTab() {
  const query = useApiQuery<AgentSettingsResponse>(
    ['api', 'admin', 'agent', 'control', 'settings'],
    '/admin/agent/control/settings')
  const [draft, setDraft] = useState<AgentSettingsResponse | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { if (query.data && !draft) setDraft(query.data) }, [query.data, draft])
  if (query.isError && !draft) return <QueryError error={query.error} retry={() => void query.refetch()} />
  if (query.isPending || !draft) return <p role="status">Loading rules…</p>
  const num = (field: keyof AgentSettingsResponse, label: string, step = '1') =>
    <label className="field-block">{label}
      <input type="number" lang="en" dir="ltr" inputMode="decimal" step={step} value={field === 'llm_temperature' ? Number(Number(draft[field] ?? 0).toFixed(2)) : Number(draft[field] ?? 0)}
        onChange={e => setDraft({ ...draft, [field]: Number(e.target.value) })} />
    </label>
  const save = async () => {
    setError(''); setMessage('')
    try {
      const { data } = await api.put<AgentSettingsResponse>('/admin/agent/control/settings', draft)
      setDraft(data); setMessage('Rules saved and active immediately.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Save failed') }
  }
  return <div>
    <Notice message={message} error={error} />
    <fieldset className="agent-control-section">
      <legend>Agent</legend>
      <p className="muted">Server environment stays an operator floor:
        AGENT_ENABLED=false disables the agent regardless, and protective
        rate limits can be lowered here but not raised above env values.</p>
      <label className="agent-control-check">
        <input type="checkbox" checked={Boolean(draft.enabled)}
          onChange={e => setDraft({ ...draft, enabled: e.target.checked })} />
        Agent enabled
      </label>
      <label className="field-block">Forbidden topics (one per line or comma separated)
        <textarea rows={4} value={draft.forbidden_topics || ''}
          onChange={e => setDraft({ ...draft, forbidden_topics: e.target.value })} />
      </label>
      <div className="profile-form-grid">
        {num('max_messages_per_session', 'Max messages per session')}
        {num('retrieval_limit', 'Retrieved knowledge chunks')}
        {num('retention_days', 'Conversation retention (days)')}
        {num('message_ip_limit', 'Messages per IP')}
        {num('message_ip_window_seconds', 'IP window (seconds)')}
        {num('message_session_limit', 'Messages per session window')}
        {num('message_session_window_seconds', 'Session window (seconds)')}
        {num('new_visitor_email_limit', 'New-visitor emails')}
        {num('new_visitor_email_window_seconds', 'Email window (seconds)')}
      </div>
    </fieldset>
    <fieldset className="agent-control-section">
      <legend>Model behavior</legend>
      <div className="profile-form-grid">
        {num('llm_temperature', 'Temperature (0–1)', '0.05')}
        {num('llm_max_tokens', 'Max tokens per reply')}
        {num('llm_timeout_seconds', 'Provider timeout (seconds, max 12)')}
        {num('llm_max_tool_rounds', 'Max tool rounds')}
      </div>
    </fieldset>
    <button type="button" className="button button-primary" onClick={() => void save()}>
      Save rules
    </button>
  </div>
}

type ProviderDraft = {
  id?: number; name: string; preset: string; base_url: string; model: string
  api_key: string; priority: number; enabled: boolean; daily_cap: number
  has_api_key?: boolean; calls_today?: number; tokens_today?: number
}

export function ProvidersTab() {
  const query = useApiQuery<ProviderListResponse>(
    ['api', 'admin', 'agent', 'control', 'providers'],
    '/admin/agent/control/providers')
  const [draft, setDraft] = useState<ProviderDraft | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [testing, setTesting] = useState<number | null>(null)
  const [pendingDelete, setPendingDelete] = useState<ProviderResponse | null>(null)
  const presets = (query.data?.presets || []) as
    { key: string; label: string; base_url: string; model_hint: string }[]
  const items = query.data?.items || []

  const startNew = (presetKey: string) => {
    const preset = presets.find(p => p.key === presetKey)
    setDraft({
      name: preset?.label || 'Provider', preset: presetKey,
      base_url: preset?.base_url || '', model: preset?.model_hint || '',
      api_key: '', priority: (items.length + 1) * 10, enabled: true, daily_cap: 200,
    })
  }
  const startEdit = (provider: ProviderResponse) => setDraft({
    id: provider.id, name: provider.name, preset: provider.preset,
    base_url: provider.base_url, model: provider.model, api_key: '',
    priority: provider.priority, enabled: provider.enabled,
    daily_cap: provider.daily_cap, has_api_key: provider.has_api_key,
    calls_today: provider.calls_today, tokens_today: provider.tokens_today,
  })
  const save = async () => {
    if (!draft) return
    setError(''); setMessage('')
    const payload = { ...draft, api_key: draft.api_key || undefined }
    try {
      if (draft.id) await api.patch(`/admin/agent/control/providers/${draft.id}`, payload)
      else await api.post('/admin/agent/control/providers', payload)
      setDraft(null); setMessage('Provider saved.')
      await query.refetch()
    } catch (e) { setError(e instanceof Error ? e.message : 'Save failed') }
  }
  const remove = async () => {
    if (!pendingDelete) return
    try {
      await api.delete(`/admin/agent/control/providers/${pendingDelete.id}`)
      setPendingDelete(null); setMessage('Provider deleted.')
      await query.refetch()
    } catch (e) { setError(e instanceof Error ? e.message : 'Delete failed') }
  }
  const test = async (provider: ProviderResponse) => {
    setTesting(provider.id); setError(''); setMessage('')
    try {
      const { data } = await api.post<TestResultResponse>(
        `/admin/agent/control/providers/${provider.id}/test`)
      if (data.ok) setMessage(`${provider.name}: ${data.detail}`)
      else setError(`${provider.name}: ${data.detail}`)
    } catch (e) { setError(e instanceof Error ? e.message : 'Test failed') }
    finally { setTesting(null) }
  }
  const move = async (provider: ProviderResponse, direction: -1 | 1) => {
    const sorted = [...items].sort((a, b) => a.priority - b.priority)
    const index = sorted.findIndex(p => p.id === provider.id)
    const other = sorted[index + direction]
    if (!other) return
    try {
      await api.patch(`/admin/agent/control/providers/${provider.id}`,
        { ...provider, priority: other.priority })
      await api.patch(`/admin/agent/control/providers/${other.id}`,
        { ...other, priority: provider.priority })
      await query.refetch()
    } catch (e) { setError(e instanceof Error ? e.message : 'Reorder failed') }
  }

  return <div>
    <Notice message={message} error={error} />
    {query.data && !query.data.secrets_configured && <p role="alert" className="agent-control-error">
      AGENT_SECRETS_KEY is not set (or is shorter than 32 characters) on the
      server, so API keys cannot be stored from the dashboard yet. Set it in
      the server environment first.</p>}
    <p className="muted">Providers are tried in priority order. On error, rate
      limit, or daily-cap exhaustion the next provider answers; if all fail,
      the deterministic approved-knowledge reply is used. Keys are stored
      encrypted and never shown again.</p>
    {query.isPending && <p role="status">Loading providers…</p>}
    {query.isError && <QueryError error={query.error} retry={() => void query.refetch()} />}
    {!query.isPending && !query.isError && items.length === 0 &&
      <p className="muted">No dashboard providers yet. Add Groq or Gemini below,
        or the env-configured provider keeps working as fallback.</p>}
    {items.map(provider => <article key={provider.id} className="agent-lead-card">
      <header><strong>{provider.name}</strong> · {provider.model} ·
        priority {provider.priority} · {provider.enabled ? 'enabled' : 'disabled'}</header>
      <p className="muted">{provider.base_url} · key {provider.has_api_key ? 'stored (encrypted)' : 'missing'} ·
        today {provider.calls_today || 0}/{provider.daily_cap} calls ·
        {provider.tokens_today || 0} tokens</p>
      <button type="button" onClick={() => startEdit(provider)}>Edit</button>
      <button type="button" disabled={testing === provider.id}
        onClick={() => void test(provider)}>
        {testing === provider.id ? 'Testing…' : 'Test connection'}
      </button>
      <button type="button" aria-label={`Move ${provider.name} up`}
        onClick={() => void move(provider, -1)}>↑</button>
      <button type="button" aria-label={`Move ${provider.name} down`}
        onClick={() => void move(provider, 1)}>↓</button>
      <button type="button" onClick={() => { setError(''); setPendingDelete(provider) }}>Delete</button>
    </article>)}
    <div className="agent-control-add">
      <span>Add provider:</span>
      {presets.map(preset => <button key={preset.key} type="button"
        className="button button-secondary" onClick={() => startNew(preset.key)}>
        {preset.label}
      </button>)}
    </div>
    {draft && <fieldset className="agent-control-section">
      <legend>{draft.id ? `Edit ${draft.name}` : 'New provider'}</legend>
      <div className="profile-form-grid">
        <label className="field-block">Name
          <input value={draft.name} onChange={e => setDraft({ ...draft, name: e.target.value })} /></label>
        <label className="field-block">Model
          <input value={draft.model} onChange={e => setDraft({ ...draft, model: e.target.value })} /></label>
        <label className="field-block field-wide">Base URL
          <input value={draft.base_url} onChange={e => setDraft({ ...draft, base_url: e.target.value })} /></label>
        <label className="field-block field-wide">
          API key {draft.has_api_key ? '(stored — leave empty to keep)' : ''}
          <input type="password" autoComplete="off" value={draft.api_key}
            disabled={query.data ? !query.data.secrets_configured : false}
            placeholder={draft.has_api_key ? '••••••••' : 'Paste provider API key'}
            onChange={e => setDraft({ ...draft, api_key: e.target.value })} /></label>
        <label className="field-block">Priority (lower first)
          <input type="number" lang="en" dir="ltr" inputMode="decimal" value={draft.priority}
            onChange={e => setDraft({ ...draft, priority: Number(e.target.value) })} /></label>
        <label className="field-block">Daily call cap
          <input type="number" lang="en" dir="ltr" inputMode="decimal" value={draft.daily_cap}
            onChange={e => setDraft({ ...draft, daily_cap: Number(e.target.value) })} /></label>
      </div>
      <label className="agent-control-check">
        <input type="checkbox" checked={draft.enabled}
          onChange={e => setDraft({ ...draft, enabled: e.target.checked })} />
        Enabled
      </label>
      <div>
        <button type="button" className="button button-primary" onClick={() => void save()}>
          Save provider
        </button>
        <button type="button" className="button button-secondary" onClick={() => setDraft(null)}>
          Cancel
        </button>
      </div>
    </fieldset>}
    <ConfirmDialog open={pendingDelete !== null} title="Delete provider"
      message={pendingDelete ? `Delete provider "${pendingDelete.name}"?` : ''}
      error={pendingDelete ? error : ''} onCancel={() => setPendingDelete(null)}
      onConfirm={() => void remove()} />
  </div>
}

export function NotificationsTab() {
  const query = useApiQuery<NotificationSettingsResponse>(
    ['api', 'admin', 'agent', 'control', 'notifications'],
    '/admin/agent/control/notifications')
  const [draft, setDraft] = useState<(NotificationSettingsResponse & { smtp_password: string }) | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [testing, setTesting] = useState(false)
  useEffect(() => {
    if (query.data && !draft) setDraft({ ...query.data, smtp_password: '' })
  }, [query.data, draft])
  if (query.isError && !draft) return <QueryError error={query.error} retry={() => void query.refetch()} />
  if (query.isPending || !draft) return <p role="status">Loading notification settings…</p>
  const save = async () => {
    setError(''); setMessage('')
    try {
      const { data } = await api.put<NotificationSettingsResponse>(
        '/admin/agent/control/notifications',
        { ...draft, smtp_password: draft.smtp_password || undefined })
      setDraft({ ...data, smtp_password: '' })
      setMessage('Notification settings saved.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Save failed') }
  }
  const test = async () => {
    setTesting(true); setError(''); setMessage('')
    try {
      const { data } = await api.post<TestResultResponse>(
        '/admin/agent/control/notifications/test')
      if (data.ok) setMessage(data.detail); else setError(data.detail)
    } catch (e) { setError(e instanceof Error ? e.message : 'Test failed') }
    finally { setTesting(false) }
  }
  const field = (key: 'smtp_host' | 'smtp_username' | 'smtp_from' | 'notify_email_to',
                 label: string) =>
    <label className="field-block">{label}
      <input value={draft[key]} onChange={e => setDraft({ ...draft, [key]: e.target.value })} />
    </label>
  return <div>
    <Notice message={message} error={error} />
    {query.data && !query.data.secrets_configured && <p role="alert" className="agent-control-error">
      AGENT_SECRETS_KEY is not set (or is shorter than 32 characters) on the
      server, so secrets cannot be stored from the dashboard yet. Set it in
      the server environment first.</p>}
    {draft.env_fallback_active && <p className="muted">
      Environment SMTP settings are currently active as fallback.</p>}
    <fieldset className="agent-control-section">
      <legend>Email notifications (SMTP)</legend>
      <p className="muted">For Gmail: host smtp.gmail.com, port 587, TLS on,
        username your Gmail address, password a Google App Password
        (requires 2-Step Verification) — never your account password.</p>
      <label className="agent-control-check">
        <input type="checkbox" checked={draft.enabled}
          onChange={e => setDraft({ ...draft, enabled: e.target.checked })} />
        Email notifications enabled
      </label>
      <div className="profile-form-grid">
        {field('smtp_host', 'SMTP host')}
        <label className="field-block">SMTP port
          <input type="number" lang="en" dir="ltr" inputMode="decimal" value={draft.smtp_port}
            onChange={e => setDraft({ ...draft, smtp_port: Number(e.target.value) })} /></label>
        {field('smtp_username', 'SMTP username')}
        <label className="field-block">
          SMTP password / app password {draft.has_smtp_password ? '(stored — leave empty to keep)' : ''}
          <input type="password" autoComplete="off" value={draft.smtp_password}
            placeholder={draft.has_smtp_password ? '••••••••' : 'Paste app password'}
            onChange={e => setDraft({ ...draft, smtp_password: e.target.value })} /></label>
        {field('smtp_from', 'From address')}
        {field('notify_email_to', 'Notify this email')}
      </div>
      <label className="agent-control-check">
        <input type="checkbox" checked={draft.smtp_use_tls}
          onChange={e => setDraft({ ...draft, smtp_use_tls: e.target.checked })} />
        Use STARTTLS
      </label>
    </fieldset>
    <button type="button" className="button button-primary" onClick={() => void save()}>
      Save notification settings
    </button>
    <button type="button" className="button button-secondary" disabled={testing}
      onClick={() => void test()}>
      {testing ? 'Sending…' : 'Send test email'}
    </button>
  </div>
}



type RevisionItem = {
  id: number; section: string; created_at: string | null
  restorable: boolean; snapshot: Record<string, unknown>
}
type RevisionList = { items: RevisionItem[]; total: number; page: number; page_size: number }

export function RevisionsTab() {
  const [page, setPage] = useState(1)
  const query = useApiQuery<RevisionList>(
    ['api', 'admin', 'agent', 'control', 'revisions', page],
    '/admin/agent/control/revisions', { params: { page, page_size: 20 } })
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState<RevisionItem | null>(null)
  const restore = async () => {
    if (!pending) return
    const item = pending
    setError(''); setMessage('')
    try {
      await api.post(`/admin/agent/control/revisions/${item.id}/restore`)
      setMessage(`Restored ${item.section} from revision #${item.id}.`); setPending(null)
      await query.refetch()
    } catch (e) { setError(e instanceof Error ? e.message : 'Restore failed') }
  }
  const items = query.data?.items || []
  const total = query.data?.total || 0
  return <div>
    <Notice message={message} error={error} />
    <p className="muted">Every control change is recorded here before it is
      applied. Snapshots never contain API keys or passwords. Settings and
      notification snapshots can be restored; provider changes are audit-only.</p>
    {query.isPending && <p role="status">Loading revisions…</p>}
    {query.isError && <QueryError error={query.error} retry={() => void query.refetch()} />}
    {!query.isPending && !query.isError && items.length === 0 &&
      <p className="muted">No control changes recorded yet.</p>}
    {items.map(item => <article key={item.id} className="agent-lead-card">
      <header><strong>#{item.id} · {item.section}</strong>
        {item.created_at ? ` · ${new Date(item.created_at).toLocaleString('en-GB')}` : ''}</header>
      {item.restorable &&
        <button type="button" onClick={() => { setError(''); setPending(item) }}>Restore this version</button>}
    </article>)}
    <div className="table-pagination">
      <button type="button" disabled={page <= 1}
        onClick={() => setPage(value => value - 1)}>Previous</button>
      <span>Page {page} of {Math.max(1, Math.ceil(total / 20))}</span>
      <button type="button" disabled={page >= Math.ceil(total / 20)}
        onClick={() => setPage(value => value + 1)}>Next</button>
    </div>
    <ConfirmDialog open={pending !== null} title="Restore revision" confirmLabel="Restore"
      message={pending ? `Restore ${pending.section} from revision #${pending.id}?` : ''}
      error={pending ? error : ''} onCancel={() => setPending(null)}
      onConfirm={() => void restore()} />
  </div>
}
