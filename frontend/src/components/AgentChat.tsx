import { useCallback, useEffect, useRef, useState } from 'react'
import { MessageCircle, Mic, Send, Square, Volume2, X } from 'lucide-react'
import { useMutation } from '@tanstack/react-query'
import { api, ApiError } from '../api/client'
import type { AgentMessageResponse, AgentPollResponse, AgentSessionResponse, MessageInput, SessionInput } from '../api/generated'
import '../styles/agent.css'

type Msg = { id?: number; role: 'visitor' | 'agent' | 'owner'; content: string }
type SpeechRecognitionLike = {
  lang: string; interimResults: boolean; continuous: boolean
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onend: (() => void) | null; onerror: (() => void) | null
  start: () => void; stop: () => void
}

const STORAGE_KEY = 'profile-agent-session'

const mergeMessages = (current: Msg[], incoming: Msg[]): Msg[] => {
  const byId = new Map<number, Msg>()
  const anonymous: Msg[] = []
  for (const m of [...current, ...incoming]) {
    if (m.id) byId.set(m.id, m)
    else if (!anonymous.some(a => a.role === m.role && a.content === m.content)) anonymous.push(m)
  }
  return [...byId.values()].sort((a, b) => (a.id || 0) - (b.id || 0)).concat(anonymous)
}

export default function AgentChat({ language }: { language: 'ar' | 'en' }) {
  const ar = language === 'ar'
  const [open, setOpen] = useState(false)
  const [token, setToken] = useState('')
  const [messages, setMessages] = useState<Msg[]>([])
  const [suggestions, setSuggestions] = useState<string[]>([])
  const [llmEnabled, setLlmEnabled] = useState(false)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [listening, setListening] = useState(false)
  const [error, setError] = useState('')
  const [unread, setUnread] = useState(0)
  const [liveMessage, setLiveMessage] = useState('')
  const recognition = useRef<SpeechRecognitionLike | null>(null)
  const logRef = useRef<HTMLDivElement>(null)
  const tokenRef = useRef('')
  const lastIdRef = useRef(0)
  const idleRef = useRef(0)
  const modeRef = useRef('agent')
  const pendingRef = useRef<{ content: string; clientMessageId: string } | null>(null)
  const fabRef = useRef<HTMLButtonElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const openRef = useRef(false)
  const nearBottomRef = useRef(true)
  const previousLanguageRef = useRef(language)
  const sessionMutation = useMutation({ mutationFn: async () => (await api.post<AgentSessionResponse>('/public/agent/session', { language } satisfies SessionInput)).data })
  const messageMutation = useMutation({ mutationFn: async (payload: MessageInput) => (await api.post<AgentMessageResponse>('/public/agent/message', payload, { timeout: 15000 })).data })

  useEffect(() => { openRef.current = open }, [open])
  useEffect(() => {
    // Never hijack scroll while the visitor is reading older messages.
    if (open && nearBottomRef.current) logRef.current?.scrollTo({ top: logRef.current.scrollHeight })
  }, [messages, open])
  // Restore a stored session token (without creating one) so owner replies
  // can be polled for the unread badge even before the panel is opened.
  useEffect(() => {
    try {
      const stored = sessionStorage.getItem(STORAGE_KEY)
      if (stored && !tokenRef.current) { tokenRef.current = stored; setToken(stored) }
    } catch { /* storage unavailable */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  // Cleanup speech recognition/synthesis on unmount.
  useEffect(() => () => {
    recognition.current?.stop()
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
  }, [])

  const remember = useCallback((value: string) => {
    tokenRef.current = value
    setToken(value)
    try {
      if (value) sessionStorage.setItem(STORAGE_KEY, value)
      else sessionStorage.removeItem(STORAGE_KEY)
    } catch { /* storage unavailable */ }
  }, [])

  const startSession = useCallback(async () => {
    const data = await sessionMutation.mutateAsync()
    remember(data.session_token)
    lastIdRef.current = data.greeting_message_id || 0
    setMessages([{ id: data.greeting_message_id, role: 'agent', content: data.greeting }])
    setSuggestions(data.suggestions || [])
    setLlmEnabled(Boolean(data.llm_enabled))
    return data.session_token as string
  }, [remember, sessionMutation])

  const poll = useCallback(async (sessionToken: string, afterId: number) => {
    const { data } = await api.get<AgentPollResponse>('/public/agent/messages', {
      params: { after_id: afterId },
      headers: { 'X-Agent-Session': sessionToken },
    })
    const items = (data.items || []) as Msg[]
    if (items.length) {
      const isInitialLoad = lastIdRef.current === 0 && afterId === 0
      lastIdRef.current = Math.max(lastIdRef.current, ...items.map(m => m.id || 0))
      setMessages(m => mergeMessages(m, items))
      const incoming = items.filter(m => m.role !== 'visitor')
      if (incoming.length && !isInitialLoad) {
        setLiveMessage(incoming[incoming.length - 1].content)
        if (!openRef.current) setUnread(count => count + incoming.length)
      }
    }
    return data
  }, [])

  const ensureSession = useCallback(async () => {
    if (tokenRef.current) return tokenRef.current
    let stored = ''
    try { stored = sessionStorage.getItem(STORAGE_KEY) || '' } catch { stored = '' }
    if (stored) {
      try {
        const data = await poll(stored, 0)
        if (data.mode === 'closed') throw new ApiError('closed', 404)
        remember(stored)
        return stored
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) {
          remember('')
          lastIdRef.current = 0
          setMessages([])
        } else throw e
      }
    }
    return startSession()
  }, [poll, remember, startSession])

  // Poll for owner replies: ~4s with idle backoff while open, every 20s
  // while closed (for the unread badge), paused while the tab is hidden.
  useEffect(() => {
    if (!token) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const tick = async () => {
      if (cancelled) return
      if (document.visibilityState === 'hidden') {
        timer = setTimeout(tick, 4000)
        return
      }
      try {
        const data = await poll(token, lastIdRef.current)
        modeRef.current = data.mode
      // superseded: the visitor message is stored but a concurrent
      // turn/takeover won; reply is null and polling brings the rest.
        idleRef.current = data.items.length ? 0 : Math.min(idleRef.current + 1, modeRef.current === 'owner' ? 1 : 7)
        if (data.mode === 'closed') {
          remember('')
          lastIdRef.current = 0
          return
        }
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) {
          remember('')
          lastIdRef.current = 0
          try { await startSession() } catch { /* surfaced on next send */ }
          return
        }
        idleRef.current = Math.min(idleRef.current + 1, modeRef.current === 'owner' ? 1 : 7)
      }
      if (!cancelled) timer = setTimeout(tick, open ? 4000 + idleRef.current * 4000 : 20000)
    }
    timer = setTimeout(tick, open ? 4000 : 20000)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [open, token, poll, remember, startSession])

  const stopSpeech = useCallback(() => {
    recognition.current?.stop()
    setListening(false)
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
  }, [])

  const closeChat = useCallback(() => {
    stopSpeech()
    setOpen(false)
    fabRef.current?.focus()
  }, [stopSpeech])

  const toggle = async () => {
    if (open) { closeChat(); return }
    setOpen(true)
    setUnread(0)
    nearBottomRef.current = true
    if (!tokenRef.current || messages.length === 0) {
      try { await ensureSession() } catch { setError(ar ? 'تعذر بدء المحادثة.' : 'Could not start the chat.') }
    }
  }

  // Focus the input when the panel opens.
  useEffect(() => { if (open) inputRef.current?.focus() }, [open])

  // Follow language switches: abandon the old-language session and start a
  // fresh greeting in the new language (immediately if open, on next open
  // if closed). UI strings already follow the language prop.
  const startSessionRef = useRef(startSession)
  startSessionRef.current = startSession
  useEffect(() => {
    if (previousLanguageRef.current === language) return
    previousLanguageRef.current = language
    stopSpeech()
    remember('')
    lastIdRef.current = 0
    setMessages([]); setSuggestions([]); setError(''); setUnread(0); setLiveMessage('')
    if (openRef.current) {
      void startSessionRef.current().catch(() => setError(language === 'ar' ? 'تعذر بدء المحادثة.' : 'Could not start the chat.'))
    }
  }, [language, remember, stopSpeech])

  const speak = (text: string) => {
    if (!('speechSynthesis' in window)) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = ar ? 'ar-SA' : 'en-US'
    const voice = window.speechSynthesis.getVoices().find(v => v.lang.startsWith(ar ? 'ar' : 'en'))
    if (voice) utterance.voice = voice
    window.speechSynthesis.speak(utterance)
  }

  const send = async (raw?: string, channel: 'text' | 'voice' = 'text') => {
    const content = (raw ?? input).trim()
    if (!content || busy) return
    setBusy(true); setError(''); setInput('')
    setMessages(m => [...m, { role: 'visitor', content }])
    // Reuse the same client_message_id when retrying the same content after
    // a timeout, so the server returns the stored reply instead of duplicating.
    const clientMessageId = pendingRef.current?.content === content
      ? pendingRef.current.clientMessageId
      : (window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`)
    pendingRef.current = { content, clientMessageId }
    const attempt = async (sessionToken: string) =>
      messageMutation.mutateAsync({ session_token: sessionToken, content, channel, client_message_id: clientMessageId })
    try {
      let data
      try {
        data = await attempt(await ensureSession())
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) {
          // Session expired or was closed: start fresh and resend once.
          remember('')
          lastIdRef.current = 0
          data = await attempt(await startSession())
        } else throw e
      }
      modeRef.current = data.mode
      // superseded: the visitor message is stored but a concurrent
      // turn/takeover won; reply is null and polling brings the rest.
      lastIdRef.current = Math.max(lastIdRef.current, data.visitor_message_id || 0)
      setMessages(m => mergeMessages(
        m.filter(x => x.id || x.content !== content || x.role !== 'visitor'),
        [{ id: data.visitor_message_id, role: 'visitor', content },
         ...(data.reply ? [{ id: data.reply_message_id ?? undefined, role: 'agent' as const, content: data.reply }] : [])],
      ))
      if (data.reply) setLiveMessage(data.reply)
      idleRef.current = 0
      pendingRef.current = null
    } catch {
      setInput(content)
      setError(ar ? 'تعذر الإرسال، حاول مرة أخرى أو استخدم نموذج التواصل.' : 'Could not send; retry or use the contact form.')
    } finally { setBusy(false) }
  }

  const toggleMic = () => {
    const Ctor = (window as unknown as { SpeechRecognition?: new () => SpeechRecognitionLike; webkitSpeechRecognition?: new () => SpeechRecognitionLike }).SpeechRecognition
      || (window as unknown as { webkitSpeechRecognition?: new () => SpeechRecognitionLike }).webkitSpeechRecognition
    if (!Ctor) { setError(ar ? 'المتصفح لا يدعم الإدخال الصوتي، اكتب رسالتك.' : 'Voice input is not supported in this browser; please type.'); return }
    if (listening) { recognition.current?.stop(); setListening(false); return }
    const rec = new Ctor()
    rec.lang = ar ? 'ar-SA' : 'en-US'; rec.interimResults = false; rec.continuous = false
    rec.onresult = e => { const text = e.results[0][0].transcript; setInput(current => current.trim() ? `${current.trim()} ${text}` : text) }
    rec.onend = () => setListening(false)
    rec.onerror = () => { setListening(false); setError(ar ? 'تعذر سماع الصوت، حاول مرة أخرى.' : 'Could not hear that; please retry.') }
    recognition.current = rec
    setListening(true); rec.start()
  }

  return <div className="agent-chat" dir={ar ? 'rtl' : 'ltr'}>
    {open && <section id="agent-panel" className="agent-panel" role="dialog" aria-modal="false" aria-label={ar ? 'المساعد الذكي' : 'AI assistant'}
      onKeyDown={event => { if (event.key === 'Escape') { event.stopPropagation(); closeChat() } }}>
      <header className="agent-head">
        <strong>{ar ? 'المساعد الذكي لإيبان' : "Eban's AI assistant"}</strong>
        <button type="button" onClick={closeChat} aria-label={ar ? 'إغلاق' : 'Close'}><X size={16} /></button>
      </header>
      <p className="agent-privacy">{ar
        ? 'وكيل ذكاء اصطناعي، مش إيبان نفسه. تُحفظ المحادثة ويُرسل تنبيه لإيبان عند بدء الكلام، والمهندس الحقيقي سيتواصل معك في أقرب وقت. الصوت لا يُحفظ.'
        : "An AI agent, not Eban himself. The conversation is saved and Eban is notified when you start talking; the real engineer will contact you as soon as possible. Audio is not saved."}
        {llmEnabled && (ar
          ? ' عند تفعيل نموذج اللغة، تُعالج رسائلك بواسطة مزوّد خارجي.'
          : ' With the language model enabled, your messages are processed by a third-party provider.')}</p>
      <div className="agent-live" aria-live="polite" role="status">{liveMessage}</div>
      <div className="agent-log" ref={logRef} onScroll={event => { const el = event.currentTarget; nearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80 }}>
        {messages.map((m, i) => <div key={m.id ?? `local-${i}`} className={`agent-msg ${m.role}`} dir="auto" style={{ unicodeBidi: 'plaintext', textAlign: 'start' }}>
          <span>{m.content}</span>
          {m.role !== 'visitor' && <button type="button" className="agent-speak" onClick={() => speak(m.content)}
            aria-label={ar ? 'تشغيل صوتي' : 'Play voice'}><Volume2 size={13} /></button>}
        </div>)}
        {busy && <div className="agent-msg agent"><span>…</span></div>}
      </div>
      {suggestions.length > 0 && messages.length <= 1 && <div className="agent-suggestions">
        {suggestions.map(s => <button key={s} type="button" onClick={() => void send(s)}>{s}</button>)}
      </div>}
      {error && <p className="agent-error" role="alert">{error}</p>}
      <form className="agent-form" onSubmit={e => { e.preventDefault(); void send() }}>
        <button type="button" onClick={toggleMic} aria-label={listening ? (ar ? 'إيقاف التسجيل' : 'Stop recording') : (ar ? 'إدخال صوتي' : 'Voice input')}
          className={listening ? 'agent-mic listening' : 'agent-mic'}>{listening ? <Square size={15} /> : <Mic size={15} />}</button>
        <input ref={inputRef} value={input} onChange={e => setInput(e.target.value)} maxLength={2000}
          placeholder={ar ? 'اكتب أو تحدث…' : 'Type or speak…'} aria-label={ar ? 'رسالتك' : 'Your message'} />
        <button type="submit" disabled={busy || !input.trim()} aria-label={ar ? 'إرسال' : 'Send'}><Send size={15} /></button>
      </form>
    </section>}
    <button ref={fabRef} type="button" className="agent-fab" onClick={() => void toggle()}
      aria-expanded={open} aria-controls="agent-panel"
      aria-label={`${ar ? 'محادثة المساعد الذكي' : 'Chat with the AI assistant'}${unread ? (ar ? `، ${unread} رسالة غير مقروءة` : `, ${unread} unread message${unread > 1 ? 's' : ''}`) : ''}`}>
      <MessageCircle size={20} /><span>{ar ? 'اسأل المساعد' : 'Ask my assistant'}</span>
      {unread > 0 && <span className="agent-unread" aria-hidden="true">{unread}</span>}
    </button>
  </div>
}
