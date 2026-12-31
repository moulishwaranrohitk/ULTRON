import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity, Bell, Bot, Brain, Clock, Cloud, Cpu, Download, Eye, Globe, HardDrive, ListTodo, Loader2, Mic, MicOff,
  MonitorSmartphone, PhoneCall, Play, PlugZap, Plus, RefreshCw, Rocket, Send, Server, ShieldAlert, Sparkles, Sunrise,
  Volume2, VolumeX, X,
} from 'lucide-react'
import { api, errMsg, API_BASE } from '../api'
import type { Audit, BrainStatus, Health, OperatorStatus, OpenskyStatus, Page, Provider, Reminder, Settings, Status, Task, TestProviderResult } from '../types'
import { speakText, stopSpeaking } from '../voice'
import { matchWake, WAKE_REPLIES } from '../wake'
import { ErrorBox, Loading, ModeBadge, fmtDate } from '../components/ui'
import TaskList from '../components/TaskList'
import { BRAIN_START_INTENT_KEY, BrainErrorLog, GeminiCard, PassFail, brainInfo } from '../components/status'
import { GeminiSwitchBanner, SetupChecklist, WAKE_PET_CONFIRMED_KEY, type SetupStep } from '../components/setup'
import OpenskyCard from '../components/OpenskyCard'
import CallMeCard from '../components/CallMeCard'

type CoreState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'working' | 'alert' | 'offline'

const STATE_META: Record<CoreState, { color: string; color2: string; label: string; labelColor?: string }> = {
  idle: { color: '#22d3ee', color2: '#8b5cf6', label: 'Ready — at your service, Sir' },
  listening: { color: '#34d399', color2: '#22d3ee', label: 'Listening…' },
  thinking: { color: '#a78bfa', color2: '#22d3ee', label: 'Thinking…' },
  speaking: { color: '#38bdf8', color2: '#a78bfa', label: 'Speaking' },
  working: { color: '#22d3ee', color2: '#34d399', label: 'Working on your PC' },
  // Rings stay concept cyan/violet; only the status label turns amber.
  alert: { color: '#22d3ee', color2: '#8b5cf6', label: 'Needs attention — see Brain panel', labelColor: '#fbbf24' },
  offline: { color: '#f43f5e', color2: '#7f1d1d', label: 'Backend offline' },
}

type SR = { lang: string; interimResults: boolean; continuous: boolean; start(): void; stop(): void;
  onresult: ((e: any) => void) | null; onend: (() => void) | null; onerror: ((e: any) => void) | null }
const SRClass: (new () => SR) | undefined =
  typeof window !== 'undefined'
    ? ((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition)
    : undefined

function greeting(d: Date) {
  const h = d.getHours()
  if (h < 5) return 'Still up'
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  if (h < 21) return 'Good evening'
  return 'Good night'
}

function fmtBytes(n?: number | null) {
  if (n == null || !isFinite(n)) return '—'
  const gb = n / 1e9
  return gb >= 1 ? `${gb.toFixed(gb >= 100 ? 0 : 1)} GB free` : `${(n / 1e6).toFixed(0)} MB free`
}

/** Large living ULTRON core (concept hero): layered rotating HUD rings,
 *  a swirling energy torus, tick ring and a horizontal waveform.
 *  Colour/motion are driven only by real app state (see CoreState). */
function UltronCore({ state }: { state: CoreState }) {
  const { color, color2, label, labelColor } = STATE_META[state]
  const fast = state === 'thinking' || state === 'working'
  const active = state === 'listening' || state === 'speaking' || state === 'thinking' || state === 'working'
  const wave = Array.from({ length: 44 }, (_, i) => 0.28 + 0.72 * Math.abs(Math.sin(i * 1.7)) * (0.55 + 0.45 * Math.sin(i * 0.43 + 1)))
  const ticks = Array.from({ length: 72 }, (_, i) => i * 5)
  return (
    <div className="hud-core relative mx-auto flex w-full flex-col items-center">
      <div className="relative w-full">
      <svg viewBox="0 0 520 520" className="w-full" role="img" aria-label={`ULTRON core: ${label}`}>
        <defs>
          <radialGradient id="coreGlow" cx="50%" cy="50%" r="50%">
            <stop offset="42%" stopColor={color} stopOpacity="0" />
            <stop offset="68%" stopColor={color2} stopOpacity="0.20" />
            <stop offset="84%" stopColor={color} stopOpacity="0.14" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </radialGradient>
          <filter id="coreBlur" x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="14" />
          </filter>
          <linearGradient id="torusGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={color} />
            <stop offset="52%" stopColor={color2} />
            <stop offset="100%" stopColor={color} />
          </linearGradient>
        </defs>
        <circle cx="260" cy="260" r="252" fill="url(#coreGlow)" className="hud-core-breathe" />
        {/* wide elliptical orbit lines, like the concept's floor rings */}
        <g fill="none" stroke={color} strokeOpacity="0.20">
          <ellipse cx="260" cy="260" rx="256" ry="86" strokeDasharray="2 7" />
          <ellipse cx="260" cy="260" rx="246" ry="150" strokeOpacity="0.14" strokeDasharray="90 40 20 40" />
          <ellipse cx="260" cy="452" rx="210" ry="34" stroke={color2} strokeOpacity="0.30" strokeDasharray="140 50 30 50" />
          <ellipse cx="260" cy="462" rx="150" ry="22" strokeOpacity="0.22" strokeDasharray="3 8" />
        </g>
        {/* crosshair sparkle at the top of the rings */}
        <g stroke={color} strokeOpacity="0.85" strokeWidth="1.6" strokeLinecap="round">
          <line x1="260" y1="2" x2="260" y2="26" /><line x1="248" y1="14" x2="272" y2="14" />
        </g>
        {/* tick ring */}
        <g className={fast ? 'hud-orbit-fast' : 'hud-orbit'}>
          {ticks.map(deg => (
            <line key={deg} x1="260" y1="14" x2="260" y2={deg % 45 === 0 ? '30' : '22'}
              stroke={color} strokeOpacity={deg % 45 === 0 ? 0.8 : 0.32} strokeWidth="1.6"
              transform={`rotate(${deg} 260 260)`} />
          ))}
          <circle cx="260" cy="42" r="4.5" fill={color} />
          <circle cx="478" cy="260" r="3" fill={color2} />
        </g>
        <g className={fast ? 'hud-orbit-fast-rev' : 'hud-orbit-rev'}>
          <circle cx="260" cy="260" r="228" fill="none" stroke={color} strokeOpacity="0.4"
            strokeWidth="1.6" strokeDasharray="3 12" />
          <circle cx="260" cy="260" r="212" fill="none" stroke={color2} strokeOpacity="0.55"
            strokeWidth="2.4" strokeDasharray="150 60 26 60" strokeLinecap="round" />
          <circle cx="260" cy="260" r="196" fill="none" stroke={color} strokeOpacity="0.35"
            strokeWidth="1.4" strokeDasharray="4 10" />
        </g>
        {/* blurred energy halo so the torus glows like the concept */}
        <g filter="url(#coreBlur)" className="hud-core-breathe">
          <circle cx="260" cy="260" r="150" fill="none" stroke="url(#torusGrad)"
            strokeOpacity="0.55" strokeWidth="42" strokeDasharray="340 130 220 90" strokeLinecap="round" />
          <circle cx="260" cy="260" r="118" fill="none" stroke={color2}
            strokeOpacity="0.4" strokeWidth="26" strokeDasharray="200 90 140 70" strokeLinecap="round" />
        </g>
        {/* energy torus: thick glowing arcs */}
        <g className={fast ? 'hud-orbit-fast' : 'hud-orbit'} style={{ animationDuration: fast ? '9s' : '38s' }}>
          <circle cx="260" cy="260" r="158" fill="none" stroke="url(#torusGrad)" strokeOpacity="0.30"
            strokeWidth="34" strokeDasharray="330 120 210 90" strokeLinecap="round" />
          <circle cx="260" cy="260" r="158" fill="none" stroke="url(#torusGrad)" strokeOpacity="0.85"
            strokeWidth="7" strokeDasharray="260 90 180 70" strokeLinecap="round" />
          <circle cx="260" cy="260" r="138" fill="none" stroke={color} strokeOpacity="0.75"
            strokeWidth="3" strokeDasharray="190 70 120 60" strokeLinecap="round" />
        </g>
        <g className={fast ? 'hud-orbit-fast-rev' : 'hud-orbit-rev'} style={{ animationDuration: fast ? '7s' : '26s' }}>
          <circle cx="260" cy="260" r="176" fill="none" stroke={color2} strokeOpacity="0.6"
            strokeWidth="4" strokeDasharray="120 55 230 80" strokeLinecap="round" />
          <circle cx="260" cy="260" r="120" fill="none" stroke="url(#torusGrad)" strokeOpacity="0.8"
            strokeWidth="5" strokeDasharray="150 60 90 50" strokeLinecap="round" />
          <circle cx="260" cy="260" r="106" fill="none" stroke={color} strokeOpacity="0.5"
            strokeWidth="1.8" strokeDasharray="3 8" />
        </g>
        <circle cx="260" cy="260" r="96" fill="rgba(3,7,18,0.72)" stroke={color} strokeOpacity="0.45"
          strokeWidth="1.6" className="hud-pulse-ring" />
        {/* horizontal waveform through the core, like the concept */}
        {wave.map((hgt, i) => {
          const x = 16 + i * 11.2
          const h = 92 * hgt
          return (
            <rect key={i} x={x} y={260 - h / 2} width="4" height={h} rx="2"
              fill={i % 3 === 0 ? color2 : color} opacity={active ? 0.95 : 0.55}
              className={active ? 'hud-wave-bar' : undefined}
              style={{ animationDelay: `${i * 0.05}s`, transformOrigin: `${x + 2}px 260px` }} />
          )
        })}
      </svg>
      {/* red accent halo behind the pet, echoing its black/red armour */}
      <div aria-hidden="true" className="pointer-events-none absolute left-1/2 top-1/2 h-[46%] w-[46%] -translate-x-1/2 -translate-y-1/2 rounded-full"
        style={{ background: 'radial-gradient(circle, rgba(244,63,94,0.20), rgba(244,63,94,0.05) 55%, transparent 72%)' }} />
      <img src="/ultron-pet.png" alt="ULTRON"
        className="hud-bob pointer-events-none absolute left-1/2 top-1/2 h-[52%] -translate-x-1/2 -translate-y-1/2 select-none"
        style={{ filter: `drop-shadow(0 0 26px ${color}99) drop-shadow(0 6px 18px rgba(244,63,94,0.35))` }} draggable={false} />
      </div>
      <div className="-mt-10 text-center sm:-mt-16">
        <div className="bg-gradient-to-r from-cyan-200 via-white to-violet-300 bg-clip-text text-[34px] font-extrabold leading-none tracking-[0.42em] text-transparent [text-indent:0.42em] sm:text-[44px]">
          ULTRON
        </div>
        <div className="mt-1.5 text-[11px] font-medium uppercase tracking-[0.34em] text-slate-400">
          I’m here. How can I help?
        </div>
        <div className="mt-1.5 flex items-center justify-center gap-2 text-sm font-medium" style={{ color: labelColor || color }}>
          <span className="pulse-dot inline-block h-2 w-2 rounded-full" style={{ background: labelColor || color }} />
          {label}
        </div>
      </div>
    </div>
  )
}

function Panel({ icon, title, badge, children }: {
  icon: React.ReactNode; title: string; badge?: React.ReactNode; children: React.ReactNode
}) {
  return (
    <section className="glass hud-panel p-3.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-2 text-slate-300">
          {icon}
          <span className="text-xs font-bold uppercase tracking-[0.18em]">{title}</span>
        </span>
        {badge && <span className="ml-auto">{badge}</span>}
      </div>
      <div className="mt-2.5">{children}</div>
    </section>
  )
}

const OPENSKY_SKIPPED_KEY = 'ultron-opensky-setup-skipped-v1'
function reminderTitle(r: Reminder): string {
  return r.title || r.text || r.message || 'Reminder'
}
function reminderWhen(r: Reminder): string {
  const raw = r.due_at || r.remind_at || r.scheduled_at || r.time
  if (!raw) return ''
  const d = new Date(raw)
  return isNaN(d.getTime()) ? String(raw) : d.toLocaleString()
}

export default function CommandCenter({ go }: { go: (p: Page) => void; askChat: (q: string) => void }) {
  const [health, setHealth] = useState<Health | null>(null)
  const [status, setStatus] = useState<Status | null>(null)
  const [brain, setBrain] = useState<BrainStatus | null>(null)
  const [operator, setOperator] = useState<OperatorStatus | null>(null)
  const [tasks, setTasks] = useState<Task[]>([])
  const [audit, setAudit] = useState<Audit[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [now, setNow] = useState(new Date())

  const [command, setCommand] = useState('')
  const [sending, setSending] = useState(false)
  const [exchange, setExchange] = useState<{ q: string; a: string; mode?: string;
    instant?: boolean; actionLabel?: string; durationMs?: number; narration?: string } | null>(null)
  const [listening, setListening] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [tts, setTts] = useState(false)
  const [voiceNote, setVoiceNote] = useState('')
  const [settings, setSettings] = useState<Settings | null>(null)
  const [wakeListening, setWakeListening] = useState(false)
  const [awaitingCommand, setAwaitingCommand] = useState(false)
  const [lastHeard, setLastHeard] = useState('')
  const [wakeError, setWakeError] = useState('')
  const [brainBusy, setBrainBusy] = useState('')
  const [geminiTesting, setGeminiTesting] = useState(false)
  const [geminiTest, setGeminiTest] = useState<TestProviderResult | null>(null)
  const [providers, setProviders] = useState<Provider[]>([])
  const [operatorSwitchBusy, setOperatorSwitchBusy] = useState(false)
  const [switchNotice, setSwitchNotice] = useState('')
  const [bannerResult, setBannerResult] = useState<TestProviderResult | null>(null)
  const [bannerError, setBannerError] = useState('')
  // Sir confirming wake listening is on in the desktop pet. The HUD cannot
  // see the pet's mic state, so this is labelled as his confirmation.
  const [wakePetConfirmed, setWakePetConfirmed] = useState(() => {
    try { return localStorage.getItem(WAKE_PET_CONFIRMED_KEY) === '1' } catch { return false }
  })
  const recRef = useRef<SR | null>(null)
  const transcriptRef = useRef('')
  const settingsRef = useRef<Settings | null>(null)
  const sendingRef = useRef(false)
  const wakeEnabledRef = useRef(false)
  const wakeRecRef = useRef<SR | null>(null)
  const wakeRestartRef = useRef<number | undefined>(undefined)
  const awaitingRef = useRef(false)
  const awaitingTimerRef = useRef<number | undefined>(undefined)

  const [opensky, setOpensky] = useState<OpenskyStatus | null>(null)
  const [openskyRefresh, setOpenskyRefresh] = useState(0)
  const [openskySkipped, setOpenskySkipped] = useState(() => {
    try { return localStorage.getItem(OPENSKY_SKIPPED_KEY) === '1' } catch { return false }
  })
  const [reminders, setReminders] = useState<Reminder[]>([])
  const [remindersState, setRemindersState] = useState<'loading' | 'ok' | 'unavailable' | 'offline'>('loading')
  const [reminderBusy, setReminderBusy] = useState('')
  const [taskTitle, setTaskTitle] = useState('')
  const [taskDesc, setTaskDesc] = useState('')
  const [creating, setCreating] = useState(false)
  const [notice, setNotice] = useState('')

  const load = useCallback(async () => {
    try {
      const [h, s, t, a, b, o, p] = await Promise.all([
        api.health(), api.status(), api.tasks(),
        api.audit().catch(() => []),
        api.brainStatus().catch(() => null),
        api.operatorStatus().catch(() => null),
        // Providers are the fallback for "Gemini key saved" on backends
        // whose /api/status has no gemini block yet.
        api.providers().catch(() => null),
      ])
      setHealth(h); setStatus(s); setTasks(Array.isArray(t) ? t : [])
      setAudit(Array.isArray(a) ? a : []); setBrain(b); setOperator(o); setError('')
      if (Array.isArray(p)) setProviders(p)
    } catch (e) {
      setHealth(null); setError(errMsg(e))
    } finally { setLoading(false) }
  }, [])

  useEffect(() => { load(); const id = setInterval(load, 5000); return () => clearInterval(id) }, [load])
  const loadReminders = useCallback(async () => {
    try {
      const r = await api.reminders()
      const list = Array.isArray(r) ? r : (Array.isArray(r?.reminders) ? r.reminders : [])
      // Hide finished ones if the backend reports a status.
      setReminders(list.filter(x => !x.status || !/done|complet|cancel|fired|sent/i.test(x.status)))
      setRemindersState('ok')
    } catch (e: any) {
      // 404/405 = this backend has no reminders yet; anything else is
      // most likely backend offline. Either way: honest empty panel.
      setRemindersState(e?.status === 404 || e?.status === 405 ? 'unavailable' : 'offline')
    }
  }, [])
  useEffect(() => {
    void loadReminders()
    const id = setInterval(() => { void loadReminders() }, 30000)
    return () => clearInterval(id)
  }, [loadReminders])
  const cancelReminder = async (r: Reminder) => {
    if (r.id == null || reminderBusy) return
    setReminderBusy(String(r.id))
    try {
      await api.cancelReminder(r.id)
      setReminders(prev => prev.filter(x => x.id !== r.id))
      setVoiceNote(`Reminder cancelled, Sir: ${reminderTitle(r)}`)
    } catch (e) {
      setVoiceNote(`Could not cancel that reminder, Sir: ${errMsg(e)}`)
      void loadReminders()
    } finally { setReminderBusy('') }
  }
  const setOpenskySkippedPersisted = (on: boolean) => {
    setOpenskySkipped(on)
    try {
      if (on) localStorage.setItem(OPENSKY_SKIPPED_KEY, '1')
      else localStorage.removeItem(OPENSKY_SKIPPED_KEY)
    } catch { /* private mode: skip lasts this session only */ }
  }
  useEffect(() => { const id = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(id) }, [])
  useEffect(() => {
    api.settings().then(s => { setSettings(s); settingsRef.current = s }).catch(() => { /* defaults below still work */ })
  }, [])
  useEffect(() => { settingsRef.current = settings }, [settings])
  useEffect(() => () => {
    // Leaving the HUD always stops wake listening and speech.
    wakeEnabledRef.current = false
    window.clearTimeout(wakeRestartRef.current)
    window.clearTimeout(awaitingTimerRef.current)
    try { wakeRecRef.current?.stop() } catch { /* already stopped */ }
    try { recRef.current?.stop() } catch { /* already stopped */ }
    stopSpeaking()
  }, [])

  const speak = useCallback((text: string) => {
    void speakText(text, {
      voice: settingsRef.current?.tts_voice,
      onStart: () => setSpeaking(true),
      onEnd: () => setSpeaking(false),
      onNote: note => setVoiceNote(note),
    })
  }, [])

  const sendCommand = useCallback(async (raw?: string, opts?: { forceSpeak?: boolean }) => {
    const text = (raw ?? command).trim()
    if (!text || sendingRef.current) return
    sendingRef.current = true
    setCommand(''); setSending(true); setVoiceNote('')
    try {
      const r = await api.chat(text)
      const reply = r.reply || '(empty reply)'
      // Direct-action fast path (defensive: only when backend says so).
      const rawAction = (r as any).action ?? (typeof (r as any).direct_action === 'object' ? (r as any).direct_action : undefined)
      const actionLabel = typeof rawAction === 'string' ? rawAction
        : rawAction && typeof rawAction === 'object'
          ? String(rawAction.name || rawAction.type || rawAction.action || '') || undefined
          : undefined
      const instant = !!(r.instant || r.fast_path || r.direct_action || actionLabel ||
        (r.mode && /direct|instant|fast/i.test(r.mode)))
      setExchange({ q: text, a: reply, mode: r.mode, instant, actionLabel,
        durationMs: r.duration_ms ?? r.elapsed_ms, narration: r.narration })
      if (tts || opts?.forceSpeak) speak(reply)
      load()
    } catch (e) {
      setExchange({ q: text, a: `I couldn't reach my backend, Sir. ${errMsg(e)}` })
    } finally { sendingRef.current = false; setSending(false) }
  }, [command, tts, speak, load])
  const sendCommandRef = useRef(sendCommand)
  useEffect(() => { sendCommandRef.current = sendCommand }, [sendCommand])

  const clearAwaiting = useCallback(() => {
    awaitingRef.current = false
    setAwaitingCommand(false)
    window.clearTimeout(awaitingTimerRef.current)
  }, [])

  const handleWakeTranscript = useCallback((transcript: string) => {
    const text = transcript.trim()
    if (!text) return
    // Only ever shown while wake listening is enabled (cleared on off).
    if (wakeEnabledRef.current) setLastHeard(text)
    if (sendingRef.current) return
    const hit = matchWake(text)
    if (!hit) {
      // After a bare wake phrase, the next utterance is Sir's command.
      // Otherwise non-wake speech is ignored: not shown, not stored.
      if (awaitingRef.current) {
        clearAwaiting()
        void sendCommandRef.current(text, { forceSpeak: true })
      }
      return
    }
    clearAwaiting()
    if (hit.command) {
      // Backend returns "At your service, Sir. Opening ..." as one reply.
      void sendCommandRef.current(text, { forceSpeak: true })
      return
    }
    const reply = WAKE_REPLIES[hit.kind] +
      (hit.kind === 'home' ? ' What shall I do first, Sir?' : ' What shall I do, Sir?')
    setExchange({ q: text, a: reply, mode: 'wake' })
    speak(reply)
    awaitingRef.current = true
    setAwaitingCommand(true)
    window.clearTimeout(awaitingTimerRef.current)
    awaitingTimerRef.current = window.setTimeout(() => {
      awaitingRef.current = false
      setAwaitingCommand(false)
    }, 12000)
    load()
  }, [clearAwaiting, load, speak])

  const startWakeRecognition = useCallback(() => {
    if (!SRClass || !wakeEnabledRef.current || wakeRecRef.current) return
    const rec = new SRClass()
    rec.lang = settingsRef.current?.speech_lang === 'ta-IN' ? 'ta-IN' : 'en-IN'
    rec.interimResults = true
    rec.continuous = true
    wakeRecRef.current = rec
    rec.onresult = (e: any) => {
      for (let i = e.resultIndex || 0; i < e.results.length; i++) {
        const result = e.results[i]
        if (result?.isFinal) handleWakeTranscript(result[0]?.transcript || '')
      }
    }
    rec.onerror = (e: any) => {
      const err = e.error || 'unknown'
      if (['not-allowed', 'service-not-allowed', 'audio-capture'].includes(err)) {
        wakeEnabledRef.current = false
        setWakeListening(false)
        setLastHeard('')
        clearAwaiting()
        setWakeError(`Wake listening stopped, Sir: microphone error (${err}). Allow microphone permission for ULTRON/Edge (site settings → Microphone → Allow), check the right mic is selected in Windows, then turn Wake listening on again.`)
      } else if (err === 'network') {
        setWakeError('Wake listening hiccup, Sir: the browser speech service could not be reached (network). Listening will retry by itself; typing “Hey Ultron” always works.')
      }
      // no-speech / aborted / network hiccups: onend restarts listening.
    }
    rec.onend = () => {
      if (wakeRecRef.current === rec) wakeRecRef.current = null
      if (wakeEnabledRef.current) {
        window.clearTimeout(wakeRestartRef.current)
        wakeRestartRef.current = window.setTimeout(startWakeRecognition, 600)
      }
    }
    try { rec.start() } catch {
      wakeRecRef.current = null
      if (wakeEnabledRef.current) {
        window.clearTimeout(wakeRestartRef.current)
        wakeRestartRef.current = window.setTimeout(startWakeRecognition, 1000)
      }
    }
  }, [clearAwaiting, handleWakeTranscript])

  const stopWakeListening = useCallback(() => {
    wakeEnabledRef.current = false
    setWakeListening(false)
    setLastHeard('')
    clearAwaiting()
    window.clearTimeout(wakeRestartRef.current)
    try { wakeRecRef.current?.stop() } catch { /* already stopped */ }
    wakeRecRef.current = null
  }, [clearAwaiting])

  const toggleWakeListening = () => {
    if (wakeListening) {
      stopWakeListening()
      setVoiceNote('Wake listening off, Sir. The microphone is no longer being listened to by the HUD.')
      return
    }
    if (!SRClass) {
      setWakeError('Wake listening unavailable in this window, Sir — it has no Web Speech recognition (the desktop app window / WebView2 cannot do it). Use the desktop pet’s wake listening instead, or open ULTRON in Edge app mode. Typing “Hey Ultron” here always works.')
      return
    }
    setWakeError('')
    if (listening) { try { recRef.current?.stop() } catch { /* noop */ } setListening(false) }
    wakeEnabledRef.current = true
    setWakeListening(true)
    setVoiceNote('Wake listening ON, Sir. Say “Hey Ultron” or “Daddy is home”. Non-wake speech is ignored by ULTRON; browser speech recognition may use Edge/Chrome’s online speech service.')
    window.setTimeout(startWakeRecognition, 250)
  }

  const setSpeechLang = async (lang: 'en-IN' | 'ta-IN') => {
    const current = settingsRef.current
    if (!current) {
      setVoiceNote('Settings are still loading, Sir — try the language button again in a moment.')
      return
    }
    const next = { ...current, speech_lang: lang }
    settingsRef.current = next
    setSettings(next)
    try {
      const saved = await api.saveSettings(next)
      settingsRef.current = saved
      setSettings(saved)
      setVoiceNote(lang === 'ta-IN'
        ? 'Mic language: Tamil (ta-IN), Sir. Tamil script dictation is on; say the wake phrase in English, then speak Tamil.'
        : 'Mic language: English + Tanglish (en-IN), Sir.')
      if (wakeEnabledRef.current) {
        try { wakeRecRef.current?.stop() } catch { /* onend restarts in new language */ }
      }
    } catch (e) {
      settingsRef.current = current
      setSettings(current)
      setVoiceNote(`Could not save mic language, Sir: ${errMsg(e)}`)
    }
  }

  const toggleMic = () => {
    if (!SRClass) {
      setVoiceNote('Voice input unavailable in this app/browser, Sir — try Edge/Chrome speech recognition, the pet, or typing.')
      return
    }
    if (wakeListening) {
      stopWakeListening()
      setVoiceNote('Wake listening turned off, Sir. Press the mic again for one spoken command.')
      return
    }
    if (listening) { recRef.current?.stop(); return }
    const rec = new SRClass()
    rec.lang = settingsRef.current?.speech_lang === 'ta-IN' ? 'ta-IN' : 'en-IN'
    rec.interimResults = true
    rec.continuous = false
    recRef.current = rec
    transcriptRef.current = ''
    rec.onresult = (e: any) => {
      let t = ''
      for (const r of e.results) t += r[0].transcript
      transcriptRef.current = t
      setCommand(t)
    }
    rec.onend = () => {
      setListening(false)
      const t = transcriptRef.current.trim()
      transcriptRef.current = ''
      if (t) void sendCommandRef.current(t)
    }
    rec.onerror = (e: any) => {
      setListening(false)
      setVoiceNote(`Microphone error, Sir: ${e.error || 'unknown'} — check microphone permission for ULTRON/Edge.`)
    }
    setVoiceNote(''); setListening(true)
    try { rec.start() } catch (e) {
      setListening(false)
      setVoiceNote(`Microphone could not start, Sir: ${errMsg(e)}`)
    }
  }

  const brainModel = brain?.models?.find(m => m.recommended) || brain?.models?.find(m => m.kind === 'vision') || brain?.models?.[0]
  const downloadAndStartBrain = async () => {
    if (!brainModel || brainBusy) return
    setBrainBusy('dl-start'); setVoiceNote('')
    try {
      try {
        setBrain(await api.brainDownloadAndStart(brainModel.id))
        setVoiceNote(`Downloading ${brainModel.name}, Sir — it will start by itself when ready. Watch the Brain panel.`)
      } catch (e: any) {
        // Older backend without the combined route: download now,
        // remember the intent, auto-start when the model lands.
        if (e?.status !== 404 && e?.status !== 405) throw e
        try { localStorage.setItem(BRAIN_START_INTENT_KEY, brainModel.id) } catch { /* private mode */ }
        setBrain(await api.brainDownload(brainModel.id))
        setVoiceNote(`Downloading ${brainModel.name}, Sir — ULTRON will press Start for you the moment it lands.`)
      }
      load()
    } catch (e) { setVoiceNote(`Brain download could not start, Sir: ${errMsg(e)}`) }
    finally { setBrainBusy('') }
  }
  const startBrain = async () => {
    // Start whichever model is actually downloaded (recommended first).
    const target = brainModel?.installed ? brainModel : brain?.models?.find(m => m.installed) || brainModel
    if (!target || brainBusy) return
    setBrainBusy('start')
    try { setBrain(await api.brainStart(target.id)); load() }
    catch (e) { setVoiceNote(`Brain could not start, Sir: ${errMsg(e)}`) }
    finally { setBrainBusy('') }
  }
  // Honour a remembered download-and-start intent once the model is in.
  useEffect(() => {
    if (!brain || brainBusy) return
    let intent = ''
    try { intent = localStorage.getItem(BRAIN_START_INTENT_KEY) || '' } catch { /* ignore */ }
    if (!intent) return
    const m = brain.models?.find(x => x.id === intent)
    if (m?.running || brain.state === 'running') {
      try { localStorage.removeItem(BRAIN_START_INTENT_KEY) } catch { /* ignore */ }
      return
    }
    if (m?.installed && brain.engine?.installed && ['ready', 'downloaded', 'stopped'].includes(brain.state)) {
      try { localStorage.removeItem(BRAIN_START_INTENT_KEY) } catch { /* ignore */ }
      setBrainBusy('start')
      api.brainStart(intent).then(b => { setBrain(b); load() })
        .catch(e => setVoiceNote(`Brain downloaded, Sir, but auto-start failed: ${errMsg(e)} — press Start in the Brain panel.`))
        .finally(() => setBrainBusy(''))
    }
  }, [brain, brainBusy, load])

  const testGemini = async () => {
    if (geminiTesting) return
    setGeminiTesting(true)
    try {
      const model = settingsRef.current?.operator_provider === 'gemini' || !settingsRef.current?.operator_provider
        ? (settingsRef.current?.vision_model || undefined) : undefined
      setGeminiTest(await api.testProvider('gemini', model))
    } catch (e) {
      setGeminiTest({ ok: false, provider: 'gemini', message: errMsg(e),
        hint: 'Check setup-gemini.bat was run and the backend restarted, Sir.' })
    } finally { setGeminiTesting(false); load() }
  }

  /** Save Operator provider = Gemini (vision model back to the Gemini
   *  default). With `withTest`, immediately run the Gemini text+vision
   *  test and keep the result in the banner. Fresh settings are fetched
   *  first so this never clobbers a change made elsewhere. */
  const applyGeminiOperator = async (withTest: boolean) => {
    if (operatorSwitchBusy || geminiTesting) return
    setOperatorSwitchBusy(true)
    if (withTest) setBannerError(''); else setSwitchNotice('')
    try {
      const fresh = await api.settings().catch(() => settingsRef.current)
      if (!fresh) throw new Error('Settings could not be loaded from the backend.')
      const saved = await api.saveSettings({ ...fresh, operator_provider: 'gemini', vision_model: '' })
      settingsRef.current = saved
      setSettings(saved)
      if (withTest) {
        let result: TestProviderResult
        try { result = await api.testProvider('gemini') }
        catch (e) {
          result = { ok: false, provider: 'gemini', message: errMsg(e),
            hint: 'Operator is saved as Gemini, Sir. Check the key with setup-gemini.bat, restart the backend, then test again.' }
        }
        setGeminiTest(result)
        setBannerResult(result)
      } else {
        setSwitchNotice('Operator provider saved as Gemini, Sir — now press Test Gemini in step 4.')
      }
      load()
    } catch (e) {
      const msg = `Could not switch Operator to Gemini, Sir: ${errMsg(e)}`
      if (withTest) setBannerError(msg); else setSwitchNotice(msg)
    } finally { setOperatorSwitchBusy(false) }
  }

  const setWakePetConfirmedPersisted = (on: boolean) => {
    setWakePetConfirmed(on)
    try {
      if (on) localStorage.setItem(WAKE_PET_CONFIRMED_KEY, '1')
      else localStorage.removeItem(WAKE_PET_CONFIRMED_KEY)
    } catch { /* private mode: confirmation lasts this session only */ }
  }

  const createTask = async () => {
    if (!taskTitle.trim()) return
    setCreating(true); setNotice('')
    try {
      await api.createTask(taskTitle.trim(), taskDesc.trim())
      setTaskTitle(''); setTaskDesc(''); setNotice('Task created.'); load()
    } catch (e) { setNotice(errMsg(e)) } finally { setCreating(false) }
  }

  const waiting = tasks.filter(t => t.status === 'Waiting for approval')
  const brainState = brain?.state || status?.brain?.state
  const brainRunning = brainState === 'running'
  const coreState: CoreState =
    !health && !loading ? 'offline'
    : sending ? 'thinking'
    : listening || wakeListening ? 'listening'
    : speaking ? 'speaking'
    : operator?.active_run_id ? 'working'
    : health && (brainState === 'error' || (brainState && !brainRunning && (status?.provider === 'ultron-brain' || operator?.operator_provider === 'ultron-brain'))) ? 'alert'
    : 'idle'

  const switchToOpensky = async () => {
    if (sending) return
    setExchange({ q: 'Switch to Opensky', a: 'Switching engine, Sir…' })
    try {
      const r = await api.openskySwitch('opensky')
      setExchange({ q: 'Switch to Opensky',
        a: r.reply || (r.installed === false
          ? 'Opensky is not installed yet, Sir — use the Skydive Mode panel: Check latest, Download, Install.'
          : 'Skydive Mode is active, Sir. Press Ctrl+Space and talk to Opensky.') })
      if (tts) speak(r.reply || 'Skydive Mode is active, Sir.')
    } catch (e) {
      setExchange({ q: 'Switch to Opensky',
        a: `Could not switch, Sir: ${errMsg(e)} If Opensky is not installed yet, use the Skydive Mode panel (Check latest → Download → Install).` })
    } finally { setOpenskyRefresh(n => n + 1) }
  }

  const callMe = async () => {
    if (sending) return
    setExchange({ q: 'Call me', a: 'Calling your phone, Sir…' })
    try {
      const r = await api.callMeCall()
      setExchange({ q: 'Call me',
        a: r.reply || r.message || 'Calling your phone now, Sir — pick up and talk to ULTRON.' })
    } catch (e) {
      setExchange({ q: 'Call me',
        a: `I could not call you, Sir: ${errMsg(e)} Pair your phone first in Settings → Call Me (agentring), then try again.` })
    }
  }

  const chips: { label: string; icon: React.ReactNode; run: () => void }[] = [
    { label: 'Open Chrome', icon: <Globe className="h-4 w-4" />, run: () => sendCommand('open chrome') },
    { label: 'Chrome open pannu', icon: <Globe className="h-4 w-4" />, run: () => sendCommand('chrome open pannu') },
    { label: 'Daddy is home', icon: <Sparkles className="h-4 w-4" />, run: () => sendCommand('Daddy is home', { forceSpeak: true }) },
    { label: 'குரோம் திற', icon: <Globe className="h-4 w-4" />, run: () => sendCommand('குரோம் திற') },
    { label: 'enna nyabagam iruku', icon: <Brain className="h-4 w-4" />, run: () => sendCommand('enna nyabagam iruku') },
    { label: 'What do you remember?', icon: <Brain className="h-4 w-4" />, run: () => sendCommand('what do you remember about me?') },
    { label: 'Morning brief', icon: <Sunrise className="h-4 w-4" />, run: () => sendCommand('morning brief') },
    { label: "What's on my screen?", icon: <Eye className="h-4 w-4" />, run: () => sendCommand("what's on my screen?") },
    { label: 'Pilot mode', icon: <Rocket className="h-4 w-4" />, run: () => sendCommand('pilot mode') },
    { label: 'Switch to Opensky', icon: <Rocket className="h-4 w-4" />, run: () => void switchToOpensky() },
    { label: 'Call me', icon: <PhoneCall className="h-4 w-4" />, run: () => void callMe() },
    { label: 'Operator', icon: <MonitorSmartphone className="h-4 w-4" />, run: () => go('computer') },
    { label: 'Brain', icon: <Cpu className="h-4 w-4" />, run: () => go('brain') },
    { label: 'Builder', icon: <Sparkles className="h-4 w-4" />, run: () => go('projects') },
  ]

  const bInfo = brainInfo(brainState, brain?.download)
  const brainPct = brain?.download?.percent
  const demoMode = status?.mode === 'local-demo'

  // ---- First-run setup checklist: every tick from real state ----
  const brainStateLc = (brainState || '').toLowerCase()
  const installedModel = brain?.models?.find(m => m.installed)
  const brainDownloaded = !!installedModel ||
    ['ready', 'downloaded', 'running', 'starting', 'loading', 'stopped'].includes(brainStateLc)
  const brainDownloading = brainStateLc === 'downloading' || !!brain?.models?.some(m => m.downloading)
  const brainStarting = brainStateLc === 'starting' || brainStateLc === 'loading'
  const brainErrorState = brainStateLc === 'error' || brainStateLc === 'failed'
  const brainKnown = !!brain || !!status?.brain
  const backendUp = !!health
  // Effective Operator provider (explicit choice, else "same as Chat").
  const operatorEffective = operator?.operator_provider || status?.gemini?.operator_provider ||
    operator?.gemini?.operator_provider ||
    (settings ? settings.operator_provider || settings.provider : '') || status?.provider || ''
  const operatorIsGemini = operatorEffective.toLowerCase() === 'gemini'
  const operatorDisplayName = operator?.operator_provider_name || operatorEffective
  // Key-saved: /api/status.gemini first, providers configured flag as fallback.
  const geminiKeySaved = status?.gemini?.key_saved ?? operator?.gemini?.key_saved ??
    providers.find(p => p.id === 'gemini')?.configured ??
    (operatorIsGemini ? operator?.operator_provider_configured : undefined)
  const showGeminiBanner = geminiKeySaved === true && !!operatorEffective && !operatorIsGemini
  const lastGeminiTest = geminiTest ?? status?.gemini?.last_test ?? operator?.gemini?.last_test ?? null
  const geminiTestPassed = !!lastGeminiTest?.ok &&
    lastGeminiTest.text_ok !== false && lastGeminiTest.vision_ok !== false
  const geminiTestDetail = lastGeminiTest ? (
    <>
      <span className="flex flex-wrap gap-1.5">
        <PassFail label="Text" value={lastGeminiTest.text_ok} />
        <PassFail label="Vision" value={lastGeminiTest.vision_ok} />
      </span>
      {lastGeminiTest.message && (
        <span className={`mt-1 block whitespace-pre-wrap ${geminiTestPassed ? 'text-emerald-200' : 'text-rose-200'}`}>
          {lastGeminiTest.message}
        </span>
      )}
      {lastGeminiTest.hint && <span className="mt-0.5 block text-amber-200">Hint: {lastGeminiTest.hint}</span>}
      {lastGeminiTest.tested_at && (
        <span className="mt-0.5 block text-slate-500">
          Last tested {new Date(lastGeminiTest.tested_at).toLocaleString()}
        </span>
      )}
    </>
  ) : null
  const wakeDone = wakeListening || wakePetConfirmed

  const setupSteps: SetupStep[] = [
    {
      id: 'brain-downloaded',
      title: 'Brain downloaded',
      state: brainDownloaded ? 'done' : brainDownloading ? 'busy' : !backendUp || !brainKnown ? 'blocked' : 'todo',
      detail: brainDownloaded
        ? `${installedModel?.name || brainModel?.name || 'Local brain'} is on this PC${brain?.engine?.installed ? ' · engine installed' : ''}.`
        : brainDownloading
          ? <>Downloading{brainPct != null ? ` — ${brainPct.toFixed(1)}%` : '…'}
              {brain?.download?.file ? ` · ${brain.download.file}` : ''}. Keep ULTRON open, Sir.</>
          : !backendUp
            ? 'Backend offline, Sir — start ULTRON first, then this step can be checked.'
            : !brainKnown
              ? 'The backend has not reported Brain state yet, Sir — press Refresh in a moment.'
              : 'Not downloaded yet, Sir — one click in step 2 downloads the free local brain and starts it.',
      action: !brainDownloaded && !brainDownloading
        ? <button className="btn-ghost shrink-0 whitespace-nowrap !px-2.5 !py-2 text-[11px]" onClick={() => go('brain')}>Brain page →</button>
        : undefined,
    },
    {
      id: 'brain-running',
      title: 'Brain running',
      state: brainRunning ? 'done'
        : brainDownloading || brainStarting || brainBusy ? 'busy'
        : !backendUp ? 'blocked' : 'todo',
      detail: brainRunning
        ? `Brain is awake and answering${brain?.running_model ? ` (${brain.running_model})` : ''}, Sir.`
        : brainDownloading
          ? 'Waiting for the download to land, Sir — then this turns into Start (Download + Start presses it for you).'
          : brainStarting || brainBusy === 'start'
            ? 'Loading the model into memory, Sir — can take a minute on CPU.'
            : !backendUp
              ? 'Backend offline, Sir — the Brain cannot be started until ULTRON is running.'
              : brainErrorState
                ? <>Brain hit an error, Sir{brain?.error || status?.brain?.error ? `: ${brain?.error || status?.brain?.error}` : ''} — try again, or open the Brain page for the log.</>
                : brainDownloaded
                  ? 'Downloaded but not started, Sir — this is the step that wakes ULTRON up. Press Start.'
                  : `Not downloaded or running yet, Sir. One click downloads ${brainModel?.name || 'the recommended vision brain'}${brainModel ? ` (${(brainModel.size_bytes / 1e9).toFixed(1)} GB, ${brainModel.ram_note})` : ''} and starts it automatically.`,
      action: brainRunning ? undefined
        : brainDownloading || brainStarting ? (
          <button className="btn-ghost !py-2 text-xs" disabled>
            <Loader2 className="h-4 w-4 animate-spin" />{brainDownloading ? 'Downloading…' : 'Loading…'}
          </button>
        ) : brainDownloaded ? (
          <button className="btn-primary !py-2 text-xs" disabled={!!brainBusy || !backendUp}
            onClick={() => void startBrain()}>
            <Play className="h-4 w-4" />{brainBusy === 'start' ? 'Starting…' : brainErrorState ? 'Retry Start brain' : 'Start brain'}
          </button>
        ) : (
          <button className="btn-primary !py-2 text-xs" disabled={!!brainBusy || !brainModel || !backendUp}
            onClick={() => void downloadAndStartBrain()}
            title="One click: download the recommended vision brain, then start it automatically">
            <Download className="h-4 w-4" />{brainBusy === 'dl-start' ? 'Starting…' : 'Download + Start'}
          </button>
        ),
    },
    {
      id: 'operator-gemini',
      title: 'Operator provider = Gemini',
      state: operatorIsGemini ? 'done'
        : operatorSwitchBusy ? 'busy'
        : !backendUp || !operatorEffective || geminiKeySaved === false ? 'blocked' : 'todo',
      detail: operatorIsGemini
        ? <>Gemini is the Operator’s eyes{operator?.operator_model || status?.gemini?.operator_model
            ? <> (<span className="font-mono">{operator?.operator_model || status?.gemini?.operator_model}</span>)</> : null}, Sir.
            Screenshots go to Google for fast planning; Chat can stay local.</>
        : !backendUp
          ? 'Backend offline, Sir — Operator provider cannot be checked or changed yet.'
          : !operatorEffective
            ? 'The backend has not reported the Operator provider yet, Sir — press Refresh in a moment.'
            : geminiKeySaved === false
              ? <>No Gemini key saved yet, Sir. Run <span className="font-mono">setup-gemini.bat</span> in the ULTRON
                  folder and paste the free AI Studio key into its hidden prompt (never here or in chat),
                  restart ULTRON, then switch here.</>
              : <>Operator is still <b className="text-slate-200">{operatorDisplayName}</b>, Sir — not Gemini yet,
                  so screen control uses the slower local path.
                  {geminiKeySaved === undefined
                    ? ' This backend does not report whether a Gemini key is saved; switching and testing (step 4) will tell us.'
                    : ' Your Gemini key is saved — it just was never selected.'}
                  {' '}Privacy: screenshots will go to Google.
                  {switchNotice && <span className="mt-1 block text-rose-200">{switchNotice}</span>}</>,
      action: operatorIsGemini ? undefined
        : geminiKeySaved === false ? (
          <button className="btn-ghost !py-2 text-xs" onClick={() => go('settings')}>Gemini setup in Settings →</button>
        ) : (
          <button className="btn-primary !py-2 text-xs"
            disabled={operatorSwitchBusy || geminiTesting || !backendUp || !operatorEffective}
            onClick={() => void applyGeminiOperator(false)}
            title="Save Operator provider = Google Gemini, vision model = Gemini default">
            {operatorSwitchBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Cloud className="h-4 w-4" />}
            {operatorSwitchBusy ? 'Switching…' : 'Switch Operator to Gemini'}
          </button>
        ),
    },
    {
      id: 'gemini-test',
      title: 'Test Gemini passed',
      state: geminiTestPassed ? 'done'
        : geminiTesting ? 'busy'
        : !backendUp || geminiKeySaved === false ? 'blocked' : 'todo',
      detail: geminiTesting
        ? 'Asking Gemini for a text reply and a vision reply, Sir…'
        : lastGeminiTest
          ? geminiTestDetail
          : !backendUp
            ? 'Backend offline, Sir — Gemini cannot be tested yet.'
            : geminiKeySaved === false
              ? 'No Gemini key saved yet, Sir — save one with setup-gemini.bat first, then test here.'
              : <>{switchNotice && operatorIsGemini
                    ? <span className="mb-1 block text-emerald-200">{switchNotice}</span> : null}
                  Not tested yet, Sir. This checks Gemini text and vision separately.
                  {!operatorIsGemini && ' You can test before switching, but step 3 is what makes the Operator actually use Gemini.'}</>,
      action: (
        <button className={`${geminiTestPassed ? 'btn-ghost' : 'btn-primary'} !py-2 text-xs`}
          disabled={geminiTesting || operatorSwitchBusy || !backendUp || geminiKeySaved === false}
          onClick={() => void testGemini()}
          title="Ask Gemini for a text reply and a vision reply, and show each result separately">
          {geminiTesting ? <Loader2 className="h-4 w-4 animate-spin" /> : <PlugZap className="h-4 w-4" />}
          {geminiTesting ? 'Testing Gemini…' : geminiTestPassed ? 'Test again' : lastGeminiTest ? 'Test Gemini again' : 'Test Gemini'}
        </button>
      ),
    },
    {
      id: 'wake-listening',
      title: 'Wake listening on',
      state: wakeDone ? 'done' : 'todo',
      detail: wakeListening
        ? 'Listening in this window, Sir — say “Hey Ultron” or “Daddy is home”. Non-wake speech is ignored by ULTRON.'
        : wakePetConfirmed
          ? 'You confirmed wake listening is on in the desktop pet, Sir (pet menu Wake test). The HUD cannot see the pet’s mic state, so this tick is your confirmation.'
          : !SRClass
            ? <>This app window cannot listen (no Web Speech recognition), Sir. Right-click the
                <b className="text-slate-200"> desktop pet</b> and turn on wake listening / run its
                <b className="text-slate-200"> Wake test</b>, then confirm here. Typing “Hey Ultron” always works.</>
            : <>Off right now, Sir. Turn it on here to say “Hey Ultron” / “Daddy is home”, or use the
                desktop pet’s wake listening (right-click the pet) and confirm. Browser speech
                recognition may use Edge/Chrome’s online speech service.
                {wakeError && <span className="mt-1 block text-amber-200">{wakeError}</span>}</>,
      action: wakeListening ? (
        <button className="btn-ghost !py-2 text-xs" onClick={toggleWakeListening}>
          <MicOff className="h-4 w-4" />Turn wake off
        </button>
      ) : wakePetConfirmed ? (
        <button className="btn-ghost !py-2 text-xs" onClick={() => setWakePetConfirmedPersisted(false)}>
          Pet wake is off now
        </button>
      ) : (
        <>
          {!!SRClass && (
            <button className="btn-primary !py-2 text-xs" onClick={toggleWakeListening} aria-pressed={wakeListening}>
              <Mic className="h-4 w-4" />Turn wake listening on
            </button>
          )}
          <button className={`${SRClass ? 'btn-ghost' : 'btn-primary'} !py-2 text-xs`}
            onClick={() => setWakePetConfirmedPersisted(true)}
            title="Confirm wake listening is on in the desktop pet (right-click the pet → wake listening / Wake test)">
            <Mic className="h-4 w-4" />Pet wake is on
          </button>
        </>
      ),
    },
    {
      id: 'opensky-optional',
      title: 'Skydive Mode (Opensky) — extra live voice engine',
      optional: true,
      state: opensky?.installed ? 'done' : !backendUp || !opensky ? 'blocked' : 'todo',
      detail: opensky?.installed
        ? <>Opensky{opensky.version ? ` v${String(opensky.version).replace(/^v/i, '')}` : ''} is installed, Sir.
            Press <b className="text-slate-200">Ctrl+Space</b> for its live voice bar, or switch engines
            in the Skydive Mode panel. ULTRON stays your main assistant.</>
        : openskySkipped
          ? <>Skipped, Sir — no problem. ULTRON works fully without it. Add Skydive Mode any time
              from the Operator page or Settings if you want the fast Ctrl+Space live voice bar.</>
          : !backendUp || !opensky
            ? 'Backend has not reported Opensky status yet, Sir. This step is optional and never blocks ULTRON setup.'
            : <>Optional, Sir — skip it and ULTRON still works fully. Opensky adds a Skydive-style
                <b className="text-slate-200"> Ctrl+Space</b> live voice bar (about 192 MB download,
                your approval at every step).</>,
      action: opensky?.installed ? (
        <button className="btn-ghost !py-2 text-xs" onClick={() => go('computer')}>
          <Rocket className="h-4 w-4" />Skydive Mode →
        </button>
      ) : openskySkipped ? (
        <button className="btn-ghost !py-2 text-xs" onClick={() => setOpenskySkippedPersisted(false)}>
          Show Opensky step again
        </button>
      ) : (
        <>
          <button className="btn-ghost !py-2 text-xs" onClick={() => go('computer')}>
            <Rocket className="h-4 w-4" />Set up Opensky →
          </button>
          <button className="btn-ghost !py-2 text-xs" onClick={() => setOpenskySkippedPersisted(true)}
            title="Skip Opensky for now — ULTRON setup still completes without it">
            Skip for now
          </button>
        </>
      ),
    },
  ]

  return (
    <div>
      {/* Concept-style top strip: greeting + clock left, live status right */}
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-3">
          <h1 className="text-[22px] font-bold leading-tight tracking-wide text-white">{greeting(now)}, Sir.</h1>
          <p className="text-[13px] text-slate-400">
            {now.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}
            {' · '}<span className="font-mono text-cyan-200">{now.toLocaleTimeString()}</span>
            <span className="hidden xl:inline">{' · '}English, Tamil, Tanglish</span>
          </p>
        </div>
        <span className="flex items-center gap-2">
          <span className={`badge ring-1 ${opensky?.active_engine === 'opensky'
            ? 'bg-violet-400/20 text-violet-100 ring-violet-400/60'
            : opensky?.active_engine === 'ultron'
              ? 'bg-cyan-400/15 text-cyan-200 ring-cyan-400/50'
              : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}
            title="Active computer-control engine, from the backend">
            <Rocket className="h-3 w-3" />
            {opensky?.active_engine === 'opensky' ? 'Engine: Skydive Mode active'
              : opensky?.active_engine === 'ultron' ? 'Engine: ULTRON'
              : 'Engine: checking…'}
          </span>
          <button className="btn-ghost !py-1.5 text-xs" onClick={load}><RefreshCw className="h-4 w-4" />Refresh</button>
        </span>
      </div>

      {error && (
        <div className="mb-4">
          <ErrorBox msg={`Backend offline — ${error}\nKeep the ULTRON Backend window open (closing this app window is fine; the desktop pet stays). If ULTRON is fully closed, double-click start-ultron-app.bat or the Desktop ULTRON icon. The app expects the backend at ${API_BASE}.`} />
        </div>
      )}
      {loading && !status ? <Loading label="Waking ULTRON…" /> : (
        <>
          {/* Missed-selection prompt + first-run checklist, prominent
              above the core until every step ticks from real state. */}
          <GeminiSwitchBanner prompt={showGeminiBanner} busy={operatorSwitchBusy}
            result={bannerResult} error={bannerError}
            onApplyTest={() => void applyGeminiOperator(true)}
            onDismissResult={() => setBannerResult(null)} />
          <SetupChecklist steps={setupSteps} loaded={!loading} />
          <div className="hud-stage">
            <div className="hud-stars" aria-hidden="true" />
            <div className="grid items-start gap-3.5 xl:grid-cols-[262px_minmax(0,1fr)_282px]">
              {/* Left column: Brain / Gemini / Memory */}
              <div className="order-2 space-y-3 xl:order-1">
                <Panel icon={<Cpu className="h-4 w-4 text-cyan-300" />} title="Brain">
                  <div className={`text-lg font-bold ${brainRunning ? 'text-emerald-300' : brainState === 'error' ? 'text-rose-300' : 'text-white'}`}>
                    {bInfo.label}
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-slate-400">
                    {brain?.running_model || brainModel?.name || 'Built-in local brain'}
                    {brain?.engine?.installed ? ' · engine installed' : ' · engine not downloaded yet'}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-500">{bInfo.hint}</p>
                  {brainState === 'downloading' && (
                    <div className="mt-3">
                      <div className="h-2.5 overflow-hidden rounded-full bg-slate-800">
                        <div className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-violet-500 transition-all"
                          style={{ width: `${Math.min(100, Math.max(0, brainPct ?? 0))}%` }} />
                      </div>
                      <p className="mt-1 text-xs text-cyan-200">
                        {brainPct != null ? `${brainPct.toFixed(1)}% downloaded` : 'Downloading…'}
                        {brain?.download?.file ? ` · ${brain.download.file}` : ''}
                      </p>
                    </div>
                  )}
                  <BrainErrorLog error={brain?.error || status?.brain?.error}
                    logTail={brain?.log_tail || status?.brain?.log_tail} />
                  <div className="mt-2.5 flex gap-1.5">
                    {(brainState === 'not_downloaded' || !brainModel?.installed) && brainState !== 'downloading' && (
                      <button className="btn-primary min-w-0 flex-1 justify-center whitespace-nowrap !px-2 !py-2 text-[11px]" disabled={!!brainBusy || !brainModel}
                        onClick={() => void downloadAndStartBrain()}
                        title="One click: download the recommended vision brain, then start it automatically">
                        <Download className="h-4 w-4" />
                        {brainBusy === 'dl-start' ? 'Starting…' : 'Download + Start'}
                      </button>
                    )}
                    {brainModel?.installed && !brainRunning && brainState !== 'downloading' && (
                      <button className="btn-primary !py-2 text-xs" disabled={!!brainBusy || brainState === 'starting' || brainState === 'loading'}
                        onClick={() => void startBrain()}>
                        <Play className="h-4 w-4" />
                        {brainState === 'starting' || brainState === 'loading' || brainBusy === 'start' ? 'Loading…' : 'Start brain'}
                      </button>
                    )}
                    <button className="btn-ghost shrink-0 whitespace-nowrap !px-2.5 !py-2 text-[11px]" onClick={() => go('brain')}>Brain page →</button>
                  </div>
                </Panel>

                <Panel icon={<Cloud className="h-4 w-4 text-amber-300" />} title="Gemini"
                  badge={status?.gemini?.last_test
                    ? (status.gemini.last_test.ok
                      ? <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/50">READY</span>
                      : <span className="badge bg-rose-400/15 text-rose-300 ring-1 ring-rose-400/50">TEST FAILED</span>)
                    : <span className="badge bg-slate-400/15 text-slate-300 ring-1 ring-slate-400/40">NOT TESTED</span>}>
                  <GeminiCard compact gemini={status?.gemini}
                    keySavedFallback={providers.find(p => p.id === 'gemini')?.configured ??
                      (operator?.operator_provider === 'gemini' ? operator.operator_provider_configured : undefined)}
                    operatorProvider={operator?.operator_provider || status?.gemini?.operator_provider}
                    operatorModel={operator?.operator_model || operator?.vision_model}
                    onTest={() => void testGemini()} testing={geminiTesting} testResult={geminiTest} />
                  <button className="mt-1.5 text-xs font-medium text-cyan-300 hover:underline" onClick={() => go('settings')}>
                    Gemini setup in Settings →
                  </button>
                </Panel>

                <Panel icon={<Brain className="h-4 w-4 text-violet-300" />} title="Memory"
                  badge={status?.memory_count != null
                    ? <span className="text-xs font-semibold tracking-wider text-cyan-300">{status.memory_count} ITEMS</span> : undefined}>
                  <div className="text-lg font-bold text-white">
                    {status?.memory_count ?? '—'} <span className="text-sm font-normal text-slate-400">things remembered</span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">Say “remember …”, “nyabagam vechuko …” or ask “enna nyabagam iruku”.</p>
                  <button className="mt-2 text-xs font-medium text-cyan-300 hover:underline" onClick={() => go('memory')}>Open Memory →</button>
                </Panel>

                <Panel icon={<Bell className="h-4 w-4 text-amber-300" />} title="Reminders"
                  badge={remindersState === 'ok' && reminders.length
                    ? <span className="text-xs font-semibold tracking-wider text-amber-300">{reminders.length} SET</span> : undefined}>
                  {remindersState === 'loading' ? (
                    <p className="flex items-center gap-2 text-xs text-slate-400">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-300" />Checking reminders, Sir…
                    </p>
                  ) : remindersState === 'unavailable' ? (
                    <p className="text-xs leading-relaxed text-slate-500">
                      Reminders are not available on this backend yet, Sir.
                    </p>
                  ) : remindersState === 'offline' ? (
                    <p className="text-xs leading-relaxed text-slate-500">
                      Backend offline, Sir — reminders cannot be checked right now.
                    </p>
                  ) : reminders.length ? (
                    <ul className="space-y-1.5">
                      {reminders.slice(0, 5).map((r, i) => (
                        <li key={r.id ?? i} className="flex items-start gap-2 rounded-lg border border-slate-700/60 bg-slate-950/50 px-2.5 py-2">
                          <Bell className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-xs font-medium text-slate-200">{reminderTitle(r)}</span>
                            {reminderWhen(r) && <span className="block text-[11px] text-slate-500">{reminderWhen(r)}</span>}
                          </span>
                          {r.id != null && (
                            <button className="shrink-0 rounded-md p-1 text-slate-400 transition hover:bg-rose-500/15 hover:text-rose-300 disabled:opacity-40"
                              disabled={reminderBusy !== ''} onClick={() => void cancelReminder(r)}
                              title={`Cancel reminder: ${reminderTitle(r)}`}
                              aria-label={`Cancel reminder: ${reminderTitle(r)}`}>
                              {reminderBusy === String(r.id)
                                ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                : <X className="h-3.5 w-3.5" />}
                            </button>
                          )}
                        </li>
                      ))}
                      {reminders.length > 5 && (
                        <li className="text-[11px] text-slate-500">+ {reminders.length - 5} more, Sir</li>
                      )}
                    </ul>
                  ) : (
                    <p className="text-xs leading-relaxed text-slate-500">
                      No reminders set, Sir. Say “remind me …” and they will show here.
                    </p>
                  )}
                </Panel>

                <CallMeCard variant="compact" />
              </div>

              {/* Centre: living core + system strip */}
              <div className="order-1 min-w-0 xl:order-2">
                <UltronCore state={coreState} />
                <section className="glass hud-panel mx-auto mt-3 w-full max-w-[640px] p-3.5" aria-label="System">
                  <div className="flex flex-wrap items-center gap-2">
                    <Server className="h-4 w-4 text-cyan-300" />
                    <span className="text-xs font-bold uppercase tracking-[0.18em] text-slate-300">System</span>
                    <span className={`ml-auto badge ring-1 ${health ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50' : 'bg-rose-400/15 text-rose-300 ring-rose-400/50'}`}>
                      {health ? 'BACKEND ONLINE' : 'BACKEND OFFLINE'}
                    </span>
                  </div>
                  <div className="mt-2.5 grid grid-cols-2 gap-2 text-center sm:grid-cols-4">
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Chat brain</div>
                      <div className="mt-0.5 break-words text-sm font-semibold text-white">{status?.provider || '—'}</div>
                      <div className="break-all text-[11px] text-slate-500">{status?.model || ''}</div>
                    </div>
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Mode</div>
                      <div className="mt-1 flex justify-center"><ModeBadge mode={status?.mode} /></div>
                      {!status?.mode && <div className="text-sm font-semibold text-white">—</div>}
                    </div>
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Disk</div>
                      <div className="mt-0.5 text-sm font-semibold text-white">{fmtBytes(brain?.disk_free_bytes ?? status?.disk_free_bytes)}</div>
                      <div className="text-[11px] text-slate-500">free on this PC</div>
                    </div>
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Agents</div>
                      <div className="mt-0.5 flex items-center justify-center gap-1.5 text-sm font-semibold text-white">
                        <Bot className="h-4 w-4 text-slate-400" />
                        {Array.isArray(status?.agents) ? status.agents.length : status?.agents ?? '—'}
                      </div>
                      <div className="text-[11px] text-slate-500">{health?.version ? `ULTRON v${health.version}` : ''}</div>
                    </div>
                  </div>
                  {demoMode && (
                    <p className="mt-3 rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-2 text-center text-xs text-amber-100">
                      <b>LOCAL DEMO mode:</b> no real AI is answering yet, Sir. Download + Start the Brain
                      (left panel) or save a Gemini key in Settings — then this label disappears.
                    </p>
                  )}
                </section>
              </div>

              {/* Right column: Operator / Tasks / Live activity */}
              <div className="order-3 space-y-3">
                <Panel icon={<MonitorSmartphone className="h-4 w-4 text-emerald-300" />} title="Operator"
                  badge={operator?.active_run_id
                    ? <span className="badge bg-cyan-400/15 text-cyan-300 ring-1 ring-cyan-400/50">WORKING</span>
                    : operator?.available
                      ? <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/50">READY</span>
                      : <span className="badge bg-rose-400/15 text-rose-300 ring-1 ring-rose-400/50">UNAVAILABLE</span>}>
                  <div className="text-lg font-bold text-white">
                    {operator?.active_run_id ? `Run #${operator.active_run_id} active`
                      : operator?.available ? 'Ready, Sir' : 'Unavailable'}
                  </div>
                  <p className="mt-1 line-clamp-4 text-xs leading-relaxed text-slate-400">
                    {operator?.emergency_stopped
                      ? 'Emergency stop engaged — reset it on the Operator page.'
                      : operator?.available
                        ? `Screen control ready${operator.screen ? ` · ${operator.screen.width}×${operator.screen.height}` : ''}${operator.mock ? ' · MOCK test screen' : ''}`
                        : operator?.reason || 'Screen control not available here.'}
                  </p>
                  {operator?.operator_provider && (
                    <p className={`mt-1.5 text-xs ${operator.operator_cloud ? 'text-amber-300' : 'text-slate-500'}`}>
                      {operator.operator_provider_name || operator.operator_provider}
                      {operator.operator_model ? ` · ${operator.operator_model}` : ''}
                      {operator.operator_cloud ? ' · cloud vision — screenshots sent to provider' : ' · local vision'}
                      {!operator.operator_provider_configured && operator.operator_provider !== 'ultron-brain'
                        ? ' · DEMO planner only until configured' : ''}
                    </p>
                  )}
                  <button className="btn-ghost mt-3 !py-2 text-xs" onClick={() => go('computer')}>
                    <MonitorSmartphone className="h-4 w-4" />Open Operator
                  </button>
                </Panel>

                <OpenskyCard variant="compact" onStatus={setOpensky} refreshSignal={openskyRefresh} />

                <Panel icon={<ListTodo className="h-4 w-4 text-cyan-300" />} title="Tasks"
                  badge={waiting.length
                    ? <span className="badge bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/50">{waiting.length} NEED APPROVAL</span>
                    : undefined}>
                  <div className="text-lg font-bold text-white">
                    {status?.active_tasks ?? tasks.filter(t => !['Completed', 'Failed', 'Cancelled'].includes(t.status)).length} active
                    <span className="text-sm font-normal text-slate-400"> · {status?.total_tasks ?? tasks.length} total</span>
                  </div>
                  {tasks.length ? (
                    <ul className="mt-2 space-y-1.5 text-sm">
                      {tasks.slice(0, 4).map(t => (
                        <li key={t.id} className="flex items-center gap-2 text-slate-300">
                          <span className={`h-2 w-2 shrink-0 rounded-full ${t.status === 'Completed' ? 'bg-emerald-400' : t.status === 'Waiting for approval' ? 'bg-amber-400 pulse-dot' : t.status === 'Failed' ? 'bg-rose-400' : 'bg-cyan-300'}`} />
                          <span className="min-w-0 flex-1 truncate">{t.title}</span>
                          <span className="shrink-0 text-[11px] text-slate-500">{t.status}</span>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="mt-1 text-xs text-slate-500">No tasks yet, Sir — create one below.</p>}
                </Panel>

                <Panel icon={<Activity className="h-4 w-4 text-cyan-300" />} title="Live activity"
                  badge={<span className="text-xs font-semibold tracking-wider text-cyan-300">LIVE</span>}>
                  {audit.length ? (
                    <ul className="max-h-44 space-y-2 overflow-auto text-sm">
                      {audit.slice(0, 8).map(a => (
                        <li key={a.id} className="flex gap-2.5">
                          <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-violet-400" />
                          <span className="min-w-0">
                            <span className="block truncate text-slate-200">{a.action}</span>
                            {a.detail && <span className="block truncate text-xs text-slate-500">{a.detail}</span>}
                            <span className="block text-[11px] text-slate-600">{fmtDate(a.created_at)}</span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="text-sm text-slate-500">No activity recorded yet, Sir.</p>}
                </Panel>
              </div>
            </div>

            {/* Approvals — impossible to miss */}
            {!!waiting.length && (
              <section className="glass mt-5 border-amber-400/40 p-5" aria-label="Waiting for approval">
                <h2 className="mb-2 flex items-center gap-2 font-semibold text-amber-200">
                  <ShieldAlert className="h-5 w-5" />Waiting for your approval ({waiting.length}), Sir
                </h2>
                <p className="mb-3 text-sm text-slate-400">
                  ULTRON paused these because they need your permission before continuing.
                </p>
                <TaskList tasks={waiting} onChanged={load} />
              </section>
            )}

            {/* Last exchange */}
            {exchange && (
              <div className="fade-up mx-auto mt-5 max-w-3xl rounded-2xl border border-cyan-400/25 bg-slate-950/75 p-4 shadow-glow">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">You · {exchange.q}</div>
                <div className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-slate-100">{exchange.a}</div>
                {exchange.narration && exchange.narration !== exchange.a && (
                  <p className="mt-1.5 text-[13px] italic text-cyan-200/90">ULTRON: {exchange.narration}</p>
                )}
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  {exchange.instant && (
                    <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/50"
                      title="Done directly, without a screen-control run">
                      ⚡ Instant action{exchange.actionLabel ? `: ${exchange.actionLabel}` : ''}
                      {exchange.durationMs != null && isFinite(exchange.durationMs)
                        ? ` · ${exchange.durationMs < 1000 ? `${Math.round(exchange.durationMs)} ms` : `${(exchange.durationMs / 1000).toFixed(1)} s`}` : ''}
                    </span>
                  )}
                  {exchange.mode && <ModeBadge mode={exchange.mode} />}
                </div>
              </div>
            )}

            {/* Prominent voice command bar (concept bottom bar) */}
            <div className="sticky bottom-2 z-20 mx-auto mt-4 w-full max-w-4xl rounded-[28px] bg-[#050914]/75 p-1 backdrop-blur-md">
              <div className="hud-commandbar flex items-center gap-2 rounded-full p-2">
                <button
                  className={`shrink-0 rounded-full p-3 transition ${listening || wakeListening ? 'bg-rose-500/30 text-rose-100 ring-1 ring-rose-400/60' : 'bg-cyan-500/20 text-cyan-100 ring-1 ring-cyan-400/50 hover:bg-cyan-500/30'}`}
                  onClick={toggleMic}
                  aria-label={wakeListening ? 'Turn wake listening off' : listening ? 'Stop listening' : 'Speak a command'}
                  title={SRClass ? (wakeListening ? 'Wake listening is ON — click to turn it off' : listening ? 'Stop listening' : `Speak a command (${settings?.speech_lang === 'ta-IN' ? 'Tamil' : 'English + Tanglish'})`) : 'Voice input unavailable in this app window — use the pet, Edge app mode, or typing'}>
                  {listening || wakeListening ? <MicOff className="h-6 w-6" /> : <Mic className="h-6 w-6" />}
                </button>
                <input
                  className="min-w-0 flex-1 bg-transparent px-1 text-[15px] text-slate-100 placeholder:text-slate-500 outline-none"
                  placeholder={awaitingCommand ? 'Listening for your command, Sir…' : wakeListening ? 'Wake listening ON — say “Hey Ultron”…' : listening ? 'Listening… speak now, Sir' : 'Ask ULTRON anything, Sir — “open chrome”, “chrome open pannu”, “குரோம் திற”'}
                  value={command}
                  onChange={e => setCommand(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter') sendCommand() }}
                  aria-label="Command for ULTRON"
                />
                <span className="hidden shrink-0 items-end gap-[3px] px-1 sm:flex" aria-hidden="true">
                  {[10, 18, 26, 14, 22, 12, 20].map((h, i) => (
                    <span key={i} className={`w-[3px] rounded-full bg-gradient-to-t from-cyan-400 to-violet-400 ${listening || speaking || sending ? 'hud-wave-bar' : 'opacity-40'}`}
                      style={{ height: h, animationDelay: `${i * 0.09}s`, transformOrigin: 'center' }} />
                  ))}
                </span>
                <button
                  className={`shrink-0 rounded-full p-2.5 transition ${tts ? 'bg-violet-500/25 text-violet-100 ring-1 ring-violet-400/50' : 'text-slate-400 hover:text-cyan-200'}`}
                  onClick={() => { setTts(v => !v); if (tts) { stopSpeaking(); setSpeaking(false) } }}
                  aria-label={`Voice replies ${tts ? 'on' : 'off'}`} aria-pressed={tts}
                  title={`Neural voice replies ${tts ? 'ON' : 'OFF'} (edge-tts needs internet; built-in voice fallback offline)`}>
                  {tts ? <Volume2 className="h-5 w-5" /> : <VolumeX className="h-5 w-5" />}
                </button>
                <button
                  className="shrink-0 rounded-full bg-gradient-to-r from-cyan-400 to-blue-600 p-3 text-white shadow-glow transition hover:from-cyan-300 hover:to-blue-500 disabled:opacity-40"
                  disabled={sending || !command.trim()}
                  onClick={() => sendCommand()} title="Send command" aria-label="Send command">
                  <Send className="h-5 w-5" />
                </button>
              </div>

              {/* Wake + language row */}
              <div className="mt-2 flex flex-wrap items-center justify-center gap-2">
                <button
                  className={`btn-ghost !rounded-full !py-1 text-xs ${wakeListening ? '!border-emerald-400/60 text-emerald-200' : ''}`}
                  onClick={toggleWakeListening} aria-pressed={wakeListening}
                  title={SRClass
                    ? 'Continuous wake-phrase listening in this window. Off by default; non-wake speech is ignored.'
                    : 'This window has no Web Speech recognition — use the desktop pet wake listening or Edge app mode'}>
                  <span className={`h-2 w-2 rounded-full ${wakeListening ? 'bg-emerald-400 pulse-dot' : SRClass ? 'bg-slate-500' : 'bg-amber-400'}`} />
                  {!SRClass ? 'Wake listening: unavailable in this window'
                    : wakeListening ? (awaitingCommand ? 'Awake — listening for your command, Sir…' : 'Wake listening ON — say “Hey Ultron”')
                    : 'Wake listening OFF'}
                </button>
                <div className="flex overflow-hidden rounded-full border border-slate-700/70 text-xs" role="group" aria-label="Microphone language">
                  <button className={`px-3 py-1.5 transition ${settings?.speech_lang !== 'ta-IN' ? 'bg-cyan-500/25 text-cyan-100' : 'text-slate-400 hover:text-slate-200'}`}
                    onClick={() => void setSpeechLang('en-IN')} aria-pressed={settings?.speech_lang !== 'ta-IN'}
                    title="English + Tanglish mic recognition (en-IN)">EN · Tanglish</button>
                  <button className={`px-3 py-1.5 transition ${settings?.speech_lang === 'ta-IN' ? 'bg-cyan-500/25 text-cyan-100' : 'text-slate-400 hover:text-slate-200'}`}
                    onClick={() => void setSpeechLang('ta-IN')} aria-pressed={settings?.speech_lang === 'ta-IN'}
                    title="Tamil script mic recognition (ta-IN)">தமிழ்</button>
                </div>
                <span className="text-xs text-slate-500">
                  Voice replies: {tts ? 'ON' : 'OFF'} · Wake: “Hey Ultron” · “Daddy is home”
                </span>
              </div>
            </div>
            <div className="mx-auto max-w-4xl">
              {!SRClass && (
                <p className="mx-auto mt-2 max-w-2xl text-center text-xs leading-relaxed text-amber-300">
                  Honest note, Sir: this app window (WebView2) has no Web Speech recognition, so the mic and
                  wake listening cannot work here. Use the <b>desktop pet’s wake listening</b> (right-click the pet),
                  or open ULTRON in <b>Edge app mode</b> for mic + wake. Typing a wake phrase above always works.
                </p>
              )}
              {wakeListening && lastHeard && (
                <p className="mt-2 text-center text-xs text-slate-400">
                  Last heard: <span className="text-cyan-200">“{lastHeard}”</span>
                  <span className="text-slate-600"> (shown only while wake listening is on)</span>
                </p>
              )}
              {wakeError && <p className="mx-auto mt-2 max-w-2xl text-center text-xs leading-relaxed text-amber-300">{wakeError}</p>}
              {voiceNote && <p className="mx-auto mt-2 max-w-2xl text-center text-xs leading-relaxed text-amber-300">{voiceNote}</p>}

              <div className="mt-3 flex flex-wrap justify-center gap-2">
                {chips.map(c => (
                  <button key={c.label} className="btn-ghost !rounded-full !py-1.5 text-xs"
                    disabled={sending} onClick={c.run}>
                    {c.icon}{c.label}
                  </button>
                ))}
              </div>
              <p className="mt-3 text-center text-xs text-slate-500">
                <HardDrive className="mr-1 inline h-3.5 w-3.5" />
                Desktop pet: click for commands, double-click to open this app,
                right-click for voice replies, wake listening and quit.
                Closing this app window keeps the pet + backend running; keep the Backend window open.
              </p>
            </div>
          </div>

          {/* Below the hero: create + task cards (no table feel) */}
          <div className="mt-6 grid gap-5 xl:grid-cols-3">
            <section className="glass hud-panel p-5">
              <h2 className="mb-3 flex items-center gap-2 font-semibold text-white">
                <Clock className="h-4 w-4 text-cyan-300" />Create a task
              </h2>
              <div className="space-y-2">
                <input className="input" placeholder="New task title (e.g. Summarise my notes)"
                  value={taskTitle} onChange={e => setTaskTitle(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && createTask()} />
                <input className="input" placeholder="Description (optional)"
                  value={taskDesc} onChange={e => setTaskDesc(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && createTask()} />
                <button className="btn-primary w-full justify-center" disabled={creating || !taskTitle.trim()} onClick={createTask}>
                  <Plus className="h-4 w-4" />Create task
                </button>
              </div>
              {notice && <p className="mt-2 text-sm text-slate-300">{notice}</p>}
              <p className="mt-3 text-xs leading-relaxed text-slate-500">
                Backend: <span className="font-mono">{API_BASE}</span>
                {status?.database ? <> · DB: {status.database}</> : null}
                {' '}· <Sparkles className="inline h-3.5 w-3.5" /> {status?.provider || '—'}
                {status?.model ? ` · ${status.model}` : ''}
              </p>
            </section>
            <section className="glass hud-panel p-5 xl:col-span-2">
              <h2 className="mb-3 flex items-center gap-2 font-semibold text-white">
                <ListTodo className="h-4 w-4 text-cyan-300" />Active &amp; recent tasks
              </h2>
              <TaskList tasks={tasks.slice(0, 8)} onChanged={load} />
            </section>
          </div>
        </>
      )}
    </div>
  )
}
