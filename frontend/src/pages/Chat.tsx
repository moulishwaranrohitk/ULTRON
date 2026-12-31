import { useCallback, useEffect, useRef, useState } from 'react'
import { Mic, MicOff, Plus, Send, Square, Trash2, Volume2, VolumeX } from 'lucide-react'
import { api, streamChat, errMsg } from '../api'
import type { Conversation, Message, Provider, Settings } from '../types'
import { PageHead, ErrorBox, ModeBadge, fmtDate } from '../components/ui'
import { speakText, stopSpeaking } from '../voice'

type SR = { lang: string; interimResults: boolean; continuous: boolean; start(): void; stop(): void; onresult: ((e: any) => void) | null; onend: (() => void) | null; onerror: ((e: any) => void) | null }
const SRClass: (new () => SR) | undefined = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition

export default function Chat({ initialPrompt, clearInitial }: { initialPrompt?: string; clearInitial?: () => void }) {
  const [convs, setConvs] = useState<Conversation[]>([])
  const [convId, setConvId] = useState<number | string | undefined>()
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState(''); const [sending, setSending] = useState(false)
  const [error, setError] = useState(''); const [mode, setMode] = useState<string | undefined>()
  const [tts, setTts] = useState(false); const [listening, setListening] = useState(false); const [voiceNote, setVoiceNote] = useState('')
  const recRef = useRef<SR | null>(null); const bottomRef = useRef<HTMLDivElement>(null)
  const sentInitial = useRef(false)
  const [providers, setProviders] = useState<Provider[]>([])
  const [settings, setSettings] = useState<Settings | null>(null)
  const [savingSel, setSavingSel] = useState(false)
  useEffect(() => {
    Promise.all([api.providers(), api.settings()])
      .then(([p, s]) => { setProviders(Array.isArray(p) ? p : []); setSettings(s) })
      .catch(() => { /* selector stays hidden; chat itself still works */ })
  }, [])
  const saveSelection = async (next: Settings) => {
    setSettings(next); setSavingSel(true)
    try { setSettings(await api.saveSettings(next)) }
    catch (e) { setError(`Could not save provider/model: ${errMsg(e)}`) } finally { setSavingSel(false) }
  }
  const currentProvider = providers.find(p => p.id === settings?.provider)

  const loadConvs = useCallback(async () => { try { const c = await api.conversations(); setConvs(Array.isArray(c) ? c : []) } catch (e) { setError(errMsg(e)) } }, [])
  useEffect(() => { loadConvs() }, [loadConvs])
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, sending])

  const speak = useCallback((text: string) => {
    void speakText(text, {
      voice: settings?.tts_voice,
      onNote: note => setVoiceNote(note),
    })
  }, [settings?.tts_voice])

  const send = useCallback(async (raw?: string) => {
    const text = (raw ?? input).trim(); if (!text || sending) return
    setInput(''); setError(''); setSending(true)
    setMessages(m => [...m, { role: 'user', content: text }, { role: 'assistant', content: '' }])
    let reply = ''
    const append = (d: string) => { reply += d; setMessages(m => { const c = [...m]; c[c.length - 1] = { role: 'assistant', content: reply }; return c }) }
    try {
      try {
        const meta = await streamChat(text, convId, append)
        if (meta.conversation_id != null) setConvId(meta.conversation_id)
        if (meta.mode) setMode(meta.mode)
        if (!reply) throw new Error('empty stream')
      } catch {
        reply = ''; setMessages(m => { const c = [...m]; c[c.length - 1] = { role: 'assistant', content: '' }; return c })
        const r = await api.chat(text, convId)
        append(r.reply || '(empty reply)')
        if (r.conversation_id != null) setConvId(r.conversation_id)
        if (r.mode) setMode(r.mode)
      }
      if (tts && reply) speak(reply)
      loadConvs()
    } catch (e) {
      setError(errMsg(e))
      setMessages(m => m.filter((_, i) => i !== m.length - 1))
    } finally { setSending(false) }
  }, [input, sending, convId, tts, loadConvs, speak])

  useEffect(() => {
    if (initialPrompt && !sentInitial.current) { sentInitial.current = true; send(initialPrompt); clearInitial?.() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialPrompt])

  const openConv = async (id: number | string) => {
    setError('')
    try { const d = await api.conversation(id); setConvId(d.id); setMessages(d.messages || []) } catch (e) { setError(errMsg(e)) }
  }
  const newConv = () => { setConvId(undefined); setMessages([]); setError('') }
  const delConv = async (id: number | string) => {
    if (!confirm('Delete this conversation permanently?')) return
    try { await api.deleteConversation(id); if (id === convId) newConv(); loadConvs() } catch (e) { setError(errMsg(e)) }
  }
  const toggleMic = () => {
    if (!SRClass) return
    if (listening) { recRef.current?.stop(); return }
    const rec = new SRClass()
    rec.lang = settings?.speech_lang === 'ta-IN' ? 'ta-IN' : 'en-IN'
    rec.interimResults = true; rec.continuous = false; recRef.current = rec
    rec.onresult = (e: any) => { let t = ''; for (const r of e.results) t += r[0].transcript; setInput(t) }
    rec.onend = () => setListening(false)
    rec.onerror = (e: any) => { setListening(false); setVoiceNote(`Microphone error, Sir: ${e.error || 'unknown'} — check microphone permission for ULTRON/Edge.`) }
    setVoiceNote(''); setListening(true); rec.start()
  }

  return <div>
    <PageHead title="AI Chat" sub="Talk to ULTRON, Sir — English, Tamil or Tanglish. Replies stream in; conversations are saved by the backend.">
      <ModeBadge mode={mode}/>
      {settings && providers.length > 0 && <>
        <select className="input !w-auto !py-2" aria-label="Chat AI provider" title="Chat AI provider (saved to Settings; Operator provider is separate)" value={settings.provider} disabled={savingSel}
          onChange={e => { const p = providers.find(x => x.id === e.target.value); saveSelection({ ...settings, provider: e.target.value, model: p?.default_model || p?.models?.[0] || settings.model, vision_model: settings.operator_provider ? settings.vision_model : '' }) }}>
          {providers.map(p => <option key={p.id} value={p.id}>{p.name}{p.configured ? '' : p.id === 'ultron-brain' ? ' (download on Brain page)' : ' (no key)'}</option>)}
        </select>
        <select className="input !w-auto !py-2" aria-label="Model" title="Model (saved to Settings)" value={settings.model} disabled={savingSel || !currentProvider?.models?.length}
          onChange={e => saveSelection({ ...settings, model: e.target.value })}>
          {currentProvider?.models?.length
            ? <>{!currentProvider.models.includes(settings.model) && settings.model && <option value={settings.model}>{settings.model}</option>}
              {currentProvider.models.map(m => <option key={m} value={m}>{m}</option>)}</>
            : <option value={settings.model}>{settings.model || 'default model'}</option>}
        </select>
      </>}
      <button className="btn-ghost" onClick={() => { setTts(v => !v); if (tts) stopSpeaking() }} title="Read replies aloud with the neural voice from Settings (edge-tts needs internet; built-in voice fallback offline)">
        {tts ? <Volume2 className="h-4 w-4"/> : <VolumeX className="h-4 w-4"/>}Voice replies {tts ? 'on' : 'off'}</button>
      <button className="btn-ghost" onClick={() => stopSpeaking()} title="Stop speaking now"><Square className="h-4 w-4"/>Stop speaking</button>
    </PageHead>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    <div className="grid gap-5 lg:grid-cols-[260px_1fr]">
      <aside className="glass h-fit p-4">
        <button className="btn-primary w-full justify-center" onClick={newConv}><Plus className="h-4 w-4"/>New conversation</button>
        <div className="mt-4 space-y-1.5">
          {convs.length === 0 && <p className="text-sm text-slate-500">No saved conversations yet.</p>}
          {convs.map(c => <div key={c.id} className={`group flex items-center gap-2 rounded-lg px-2.5 py-2 text-sm ${c.id === convId ? 'bg-cyan-400/10 text-cyan-100' : 'text-slate-300 hover:bg-slate-800/60'}`}>
            <button className="min-w-0 flex-1 text-left" onClick={() => openConv(c.id)}>
              <span className="block truncate">{c.title || `Conversation ${c.id}`}</span>
              <span className="block text-xs text-slate-500">{c.message_count != null ? `${c.message_count} messages · ` : ''}{fmtDate(c.created_at)}</span>
            </button>
            <button className="shrink-0 text-slate-500 hover:text-rose-300" title="Delete conversation" onClick={() => delConv(c.id)}><Trash2 className="h-4 w-4"/></button>
          </div>)}
        </div>
      </aside>
      <section className="glass flex min-h-[60vh] flex-col p-4">
        <div className="flex-1 space-y-4 overflow-y-auto pr-1">
          {messages.length === 0 && <div className="py-14 text-center text-slate-500">
            <p className="text-lg text-slate-300">At your service, Sir. Ask ULTRON anything.</p>
            <p className="mt-1 text-sm">English, Tamil or Tanglish. These buttons really send the command:{mode === 'local-demo' ? ' (LOCAL DEMO mode — no AI brain connected yet)' : ''}</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {['open chrome', 'chrome open pannu', 'குரோம் திற', 'Hey Ultron', 'Daddy is home', 'enna nyabagam iruku'].map(example =>
                <button key={example} className="btn-ghost !rounded-full !py-1.5 text-xs" disabled={sending}
                  title={`Send “${example}”`} onClick={() => void send(example)}>{example}</button>)}
            </div></div>}
          {messages.map((m, i) => <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm leading-relaxed ${m.role === 'user'
              ? 'bg-gradient-to-br from-cyan-600 to-blue-700 text-white'
              : 'border border-slate-700/60 bg-slate-900/80 text-slate-100'}`}>
              {m.content || (sending && i === messages.length - 1 ? <span className="text-slate-400">Thinking<span className="pulse-dot">…</span></span> : '')}
            </div></div>)}
          <div ref={bottomRef}/>
        </div>
        {voiceNote && <p className="mt-2 text-xs text-amber-300">{voiceNote}</p>}
        <div className="mt-4 flex items-end gap-2">
          <button className={`btn-ghost shrink-0 ${listening ? '!border-rose-400/60 text-rose-300' : ''}`} disabled={!SRClass}
            title={SRClass ? (listening ? 'Stop listening' : `Speak instead of typing (${settings?.speech_lang === 'ta-IN' ? 'Tamil ta-IN' : 'English + Tanglish en-IN'}; change in Settings or HUD)`) : 'Voice input not available: this app/browser has no Web Speech recognition (try Edge/Chrome or the pet).'}
            onClick={toggleMic}>{listening ? <MicOff className="h-4 w-4"/> : <Mic className="h-4 w-4"/>}{listening ? 'Listening…' : 'Mic'}</button>
          <textarea className="input max-h-32 min-h-[44px] resize-y" rows={1} placeholder="Message ULTRON, Sir… “open chrome” · “chrome open pannu” · “குரோம் திற” (Enter to send)"
            value={input} onChange={e => setInput(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}/>
          <button className="btn-primary shrink-0" disabled={sending || !input.trim()} onClick={() => send()}><Send className="h-4 w-4"/>Send</button>
        </div>
        {!SRClass && <p className="mt-2 text-xs text-slate-500">Voice input unavailable in this app window (WebView2 has no Web Speech recognition), Sir — typing works normally. Use the desktop pet’s wake listening, or open ULTRON in Edge app mode for the mic.</p>}
      </section>
    </div>
  </div>
}
