import { useEffect, useRef, useState } from 'react'
import { MessageCircle, Mic, Send, Square, Volume2, X } from 'lucide-react'
import { api } from '../api/client'
import '../styles/agent.css'

type Msg = { role: 'visitor' | 'agent' | 'owner'; content: string }
type SpeechRecognitionLike = {
  lang: string; interimResults: boolean; continuous: boolean
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onend: (() => void) | null; onerror: (() => void) | null
  start: () => void; stop: () => void
}

export default function AgentChat({ language }: { language: 'ar' | 'en' }) {
  const ar = language === 'ar'
  const [open, setOpen] = useState(false)
  const [token, setToken] = useState('')
  const [messages, setMessages] = useState<Msg[]>([])
  const [suggestions, setSuggestions] = useState<string[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [listening, setListening] = useState(false)
  const [error, setError] = useState('')
  const recognition = useRef<SpeechRecognitionLike | null>(null)
  const logRef = useRef<HTMLDivElement>(null)

  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }) }, [messages, open])

  const ensureSession = async () => {
    if (token) return token
    const { data } = await api.post('/public/agent/session', { language })
    setToken(data.session_token)
    setMessages([{ role: 'agent', content: data.greeting }])
    setSuggestions(data.suggestions || [])
    return data.session_token as string
  }

  const toggle = async () => {
    setOpen(!open)
    if (!open && !token) {
      try { await ensureSession() } catch { setError(ar ? 'تعذر بدء المحادثة.' : 'Could not start the chat.') }
    }
  }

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
    try {
      const sessionToken = await ensureSession()
      const { data } = await api.post('/public/agent/message', { session_token: sessionToken, content, channel })
      setMessages(m => [...m, { role: 'agent', content: data.reply }])
    } catch {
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
    rec.onresult = e => { const text = e.results[0][0].transcript; setInput(text) }
    rec.onend = () => setListening(false)
    rec.onerror = () => { setListening(false); setError(ar ? 'تعذر سماع الصوت، حاول مرة أخرى.' : 'Could not hear that; please retry.') }
    recognition.current = rec
    setListening(true); rec.start()
  }

  return <div className="agent-chat" dir={ar ? 'rtl' : 'ltr'}>
    {open && <section className="agent-panel" aria-label={ar ? 'المساعد الذكي' : 'AI assistant'}>
      <header className="agent-head">
        <strong>{ar ? 'المساعد الذكي لإيبان' : "Eban's AI assistant"}</strong>
        <button type="button" onClick={() => setOpen(false)} aria-label={ar ? 'إغلاق' : 'Close'}><X size={16} /></button>
      </header>
      <p className="agent-privacy">{ar
        ? 'وكيل ذكاء اصطناعي، مش إيبان نفسه. تُحفظ المحادثة ويُرسل تنبيه لإيبان عند بدء الكلام، والمهندس الحقيقي سيتواصل معك في أقرب وقت. الصوت لا يُحفظ.'
        : "An AI agent, not Eban himself. The conversation is saved and Eban is notified when you start talking; the real engineer will contact you as soon as possible. Audio is not saved."}</p>
      <div className="agent-log" ref={logRef} aria-live="polite">
        {messages.map((m, i) => <div key={i} className={`agent-msg ${m.role}`}>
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
        <input value={input} onChange={e => setInput(e.target.value)} maxLength={2000}
          placeholder={ar ? 'اكتب أو تحدث…' : 'Type or speak…'} aria-label={ar ? 'رسالتك' : 'Your message'} />
        <button type="submit" disabled={busy || !input.trim()} aria-label={ar ? 'إرسال' : 'Send'}><Send size={15} /></button>
      </form>
    </section>}
    <button type="button" className="agent-fab" onClick={() => void toggle()}
      aria-expanded={open} aria-label={ar ? 'محادثة المساعد الذكي' : 'Chat with the AI assistant'}>
      <MessageCircle size={20} /><span>{ar ? 'المساعد الذكي' : 'AI assistant'}</span>
    </button>
  </div>
}
