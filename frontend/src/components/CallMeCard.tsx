import { useCallback, useEffect, useState } from 'react'
import { Loader2, MessageSquare, Moon, Phone, PhoneCall, RefreshCw, ShieldAlert } from 'lucide-react'
import { api, errMsg } from '../api'
import type { CallMeSettings, CallMeStatus } from '../types'
import { fmtDate } from './ui'

/** Call Me (agentring) card, v0.6.0. Settings gets the full card
 *  (pairing guide, test message/call, auto-call + quiet-hours toggles);
 *  the HUD gets a compact status + last-call transcript. All state is
 *  real backend state from /api/callme/* — if the backend has no such
 *  routes yet, the card says so honestly instead of faking a pairing.
 *  The agentring key is NEVER typed here: setup-agentring.bat hidden
 *  prompt only, same rule as every other provider key. */

export const AGENTRING_REPO_URL = 'https://github.com/mutonby/agentring'

const TRIGGERS: { id: string; label: string; hint: string }[] = [
  { id: 'task_completed', label: 'A task finishes', hint: 'ULTRON calls you when a long task completes.' },
  { id: 'approval_needed', label: 'Approval needed', hint: 'ULTRON calls when it is paused waiting for your approval.' },
  { id: 'reminder_due', label: 'Reminder due', hint: 'ULTRON calls when a reminder fires.' },
]

function transcriptText(status: CallMeStatus | null): string {
  const t = status?.last_call?.transcript ?? status?.last_transcript
  if (!t) return status?.last_call?.summary || ''
  if (typeof t === 'string') return t
  return t.map(x => `${x.role ? `${x.role}: ` : ''}${x.text || x.content || ''}`)
    .filter(Boolean).join('\n')
}

export default function CallMeCard({ variant = 'full' }: { variant?: 'compact' | 'full' }) {
  const compact = variant === 'compact'
  const [status, setStatus] = useState<CallMeStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [unavailable, setUnavailable] = useState(false)
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  // Settings toggles: auto-call OFF by default, quiet hours on by default
  // in the form only — nothing is saved until Sir presses Save, and the
  // backend's saved values replace these when it reports them.
  const [settingsKnown, setSettingsKnown] = useState<boolean | null>(null)
  const [autoCall, setAutoCall] = useState(false)
  const [triggers, setTriggers] = useState<Record<string, boolean>>(
    () => Object.fromEntries(TRIGGERS.map(t => [t.id, false])))
  const [quietEnabled, setQuietEnabled] = useState(true)
  const [quietStart, setQuietStart] = useState('22:00')
  const [quietEnd, setQuietEnd] = useState('07:00')

  const applySettings = useCallback((s: CallMeSettings | null | undefined) => {
    if (!s) return
    setSettingsKnown(true)
    if (s.auto_call_enabled != null) setAutoCall(!!s.auto_call_enabled)
    setTriggers(prev => {
      const next = { ...prev }
      for (const t of TRIGGERS) {
        const v = s.triggers?.[t.id] ?? (s as Record<string, unknown>)[t.id]
        if (typeof v === 'boolean') next[t.id] = v
      }
      return next
    })
    const qEnabled = s.quiet_hours?.enabled ?? s.quiet_hours_enabled
    if (qEnabled != null) setQuietEnabled(!!qEnabled)
    const qStart = s.quiet_hours?.start || s.quiet_hours_start
    const qEnd = s.quiet_hours?.end || s.quiet_hours_end
    if (qStart) setQuietStart(qStart)
    if (qEnd) setQuietEnd(qEnd)
  }, [])

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true)
    try {
      const s = await api.callMeStatus()
      setStatus(s); setLoadError(''); setUnavailable(false)
      if (s?.settings) applySettings(s.settings)
    } catch (e: any) {
      if (e?.status === 404 || e?.status === 405) setUnavailable(true)
      else setLoadError(errMsg(e))
      if (!quiet) setStatus(null)
    } finally { setLoading(false) }
  }, [applySettings])

  useEffect(() => { void load() }, [load])
  // Keep last-call/transcript reasonably fresh without hammering.
  useEffect(() => {
    const id = setInterval(() => { void load(true) }, 20000)
    return () => clearInterval(id)
  }, [load])
  useEffect(() => {
    if (compact) return
    api.callMeSettings()
      .then(r => applySettings((r as { settings?: CallMeSettings })?.settings ?? (r as CallMeSettings)))
      .catch((e: any) => {
        if (e?.status === 404 || e?.status === 405) setSettingsKnown(false)
      })
  }, [compact, applySettings])

  const paired = status?.paired ?? status?.connected
  const keySaved = status?.key_saved ?? status?.configured
  const statusLabel = unavailable ? 'Not available yet'
    : !status ? (loading ? 'Checking…' : 'Unknown — backend offline')
    : paired ? 'Paired ✓'
    : keySaved ? 'Key saved — pairing not confirmed'
    : 'Not set up yet'
  const transcript = transcriptText(status)
  const lastCallAt = status?.last_call?.at || status?.last_call?.started_at || status?.last_call?.ended_at

  const run = async (name: string, fn: () => Promise<{ reply?: string; message?: string }>, ok: string) => {
    if (busy) return
    setBusy(name); setNotice(null)
    try {
      const r = await fn()
      setNotice({ kind: 'ok', text: r?.reply || r?.message || ok })
      await load(true)
    } catch (e) {
      setNotice({ kind: 'err', text: errMsg(e) })
    } finally { setBusy('') }
  }

  const saveSettings = async () => {
    if (busy) return
    setBusy('save'); setNotice(null)
    // Flat + nested spellings: backend picks what it understands,
    // unknown fields are ignored by tolerant backends.
    const body: Record<string, unknown> = {
      auto_call_enabled: autoCall,
      triggers,
      task_completed: !!triggers.task_completed,
      approval_needed: !!triggers.approval_needed,
      reminder_due: !!triggers.reminder_due,
      quiet_hours_enabled: quietEnabled,
      quiet_hours_start: quietStart,
      quiet_hours_end: quietEnd,
      quiet_hours: { enabled: quietEnabled, start: quietStart, end: quietEnd },
    }
    try {
      await api.saveCallMeSettings(body)
      setSettingsKnown(true)
      setNotice({ kind: 'ok', text: autoCall
        ? 'Saved, Sir. Auto-call is ON for the ticked triggers, outside quiet hours.'
        : 'Saved, Sir. Auto-call stays OFF — ULTRON only calls when you say “call me”.' })
      await load(true)
    } catch (e: any) {
      if (e?.status === 404 || e?.status === 405) {
        setSettingsKnown(false)
        setNotice({ kind: 'err', text: 'This backend has no Call Me settings route yet, Sir — toggles cannot be saved. Auto-call remains off by default.' })
      } else {
        setNotice({ kind: 'err', text: `Could not save Call Me settings, Sir: ${errMsg(e)}` })
      }
    } finally { setBusy('') }
  }

  const btnCls = compact ? '!px-2.5 !py-1.5 text-[11px]' : '!py-2 text-xs'

  return (
    <section aria-label="Call Me (agentring)"
      className={`glass hud-panel ${compact ? 'p-3.5' : 'p-5'}`}>
      <div className="flex flex-wrap items-center gap-2">
        <PhoneCall className="h-4 w-4 text-emerald-300" />
        <span className="text-xs font-bold uppercase tracking-[0.18em] text-slate-300">
          Call Me · agentring
        </span>
        <span className={`ml-auto badge ring-1 ${paired
          ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50'
          : keySaved
            ? 'bg-cyan-400/15 text-cyan-300 ring-cyan-400/50'
            : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
          {statusLabel}
        </span>
      </div>

      {loading && !status && !unavailable && (
        <p className="mt-3 flex items-center gap-2 text-sm text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-cyan-300" />Checking Call Me, Sir…
        </p>
      )}
      {unavailable && (
        <p className="mt-3 text-xs leading-relaxed text-slate-400">
          Call Me is not available on this backend yet, Sir — update ULTRON,
          then this card will show pairing status here.
        </p>
      )}
      {!status && !loading && !unavailable && (
        <p className="mt-3 rounded-xl border border-amber-400/40 bg-amber-400/10 px-3 py-2.5 text-xs leading-relaxed text-amber-100">
          <b>Backend offline, Sir</b> — Call Me status cannot be checked right now
          {loadError ? <> ({loadError})</> : null}. Press Refresh once ULTRON is running.
        </p>
      )}

      {status && (
        <>
          <p className={`mt-2.5 leading-relaxed text-slate-300 ${compact ? 'text-xs' : 'text-sm'}`}>
            {paired
              ? <>Your phone is paired, Sir. Say <b className="text-emerald-200">“call me”</b> and
                  ULTRON rings your phone — talk to it like a real call.</>
              : keySaved
                ? <>Key saved, Sir, but pairing is not confirmed yet. Open the agentring app on
                    your phone, make sure you are signed in, then send a test message below.</>
                : <>ULTRON can ring your phone, Sir — say <b className="text-emerald-200">“call me”</b> and
                    talk to ULTRON like a real call. Set it up once{compact ? ' in Settings' : ' with the steps below'}.</>}
            {(status.phone || status.device) && (
              <span className="mt-0.5 block text-slate-400">
                Phone: {status.phone || status.device}{status.plan ? ` · plan: ${status.plan}` : ''}
              </span>
            )}
            {status.message && <span className="mt-0.5 block text-slate-400">{status.message}</span>}
          </p>

          {(transcript || lastCallAt) && (
            <div className="mt-3 rounded-xl border border-slate-700/70 bg-slate-950/50 px-3 py-2.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Last call{lastCallAt ? ` · ${fmtDate(lastCallAt)}` : ''}
                {status.last_call?.status ? ` · ${status.last_call.status}` : ''}
              </p>
              {transcript
                ? <p className={`mt-1 whitespace-pre-wrap text-xs leading-relaxed text-slate-300 ${compact ? 'line-clamp-4' : 'max-h-40 overflow-auto'}`}>{transcript}</p>
                : <p className="mt-1 text-xs text-slate-500">No transcript reported for that call, Sir.</p>}
            </div>
          )}

          <div className="mt-3 flex flex-wrap gap-1.5">
            {!compact && (
              <button className={`btn-ghost ${btnCls}`} disabled={busy !== ''}
                onClick={() => void run('test', () => api.callMeTestMessage(),
                  'Test message sent, Sir — check your phone.')}
                title="Send a test message to your paired phone">
                {busy === 'test' ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessageSquare className="h-4 w-4" />}
                {busy === 'test' ? 'Sending…' : 'Send test message'}
              </button>
            )}
            <button className={`btn-primary ${btnCls}`} disabled={busy !== ''}
              onClick={() => void run('call', () => api.callMeCall(),
                'Calling your phone now, Sir — pick up and talk to ULTRON.')}
              title="ULTRON rings your paired phone now">
              {busy === 'call' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Phone className="h-4 w-4" />}
              {busy === 'call' ? 'Calling…' : 'Call me now'}
            </button>
            <button className="ml-auto text-[11px] font-medium text-cyan-300 hover:underline"
              disabled={busy !== ''} onClick={() => void load()}
              title="Re-check Call Me status from the backend">
              <RefreshCw className={`mr-1 inline h-3 w-3 ${loading ? 'animate-spin' : ''}`} />Refresh
            </button>
          </div>
        </>
      )}

      {notice && (
        <p className={`mt-3 rounded-xl border px-3 py-2.5 text-xs leading-relaxed ${notice.kind === 'ok'
          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
          : 'border-rose-500/30 bg-rose-500/10 text-rose-200'}`}>
          {notice.text}
        </p>
      )}

      {!compact && (
        <div className="mt-4 space-y-4 border-t border-slate-700/60 pt-4 text-sm leading-relaxed text-slate-300">
          <div>
            <h3 className="font-semibold text-white">Pair your phone once, Sir</h3>
            <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-[13px]">
              <li>Install the <b>agentring</b> app on your phone (Play Store / App Store).</li>
              <li>Sign in free at <span className="font-mono text-cyan-200">agentring.io</span> — same account in the app.</li>
              <li>Scan the QR code in the app to pair your phone.</li>
              <li>On this PC, run <span className="font-mono text-cyan-200">setup-agentring.bat</span> in the
                ULTRON folder and paste your agentring key into its <b>hidden prompt</b> only —
                never into this page, chat, or a screenshot.</li>
              <li>Restart ULTRON, then press <b>Send test message</b> above — it should land on your phone.</li>
              <li>Then just say <b className="text-emerald-200">“call me”</b> to ULTRON, Sir. Your phone rings.</li>
            </ol>
          </div>

          <div className="rounded-2xl border border-slate-700/70 bg-slate-950/50 p-4">
            <h3 className="flex flex-wrap items-center gap-2 font-semibold text-white">
              Auto-call triggers
              <span className={`badge ring-1 ${autoCall
                ? 'bg-amber-400/15 text-amber-300 ring-amber-400/50'
                : 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40'}`}>
                {autoCall ? 'AUTO-CALL ON' : 'AUTO-CALL OFF (default)'}
              </span>
            </h3>
            <p className="mt-1 text-[13px] text-slate-400">
              Off by default, Sir — ULTRON never rings you by itself unless you turn
              this on and tick a trigger. “Call me” always works when you ask.
            </p>
            {settingsKnown === false && (
              <p className="mt-2 rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-2 text-xs text-amber-100">
                This backend has no Call Me settings route yet, Sir — these toggles
                cannot be saved, and auto-call stays off.
              </p>
            )}
            <label className="mt-3 flex cursor-pointer items-start gap-2.5">
              <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-emerald-400"
                checked={autoCall} onChange={e => setAutoCall(e.target.checked)} />
              <span><b className="text-white">Allow ULTRON to call me automatically</b>
                <span className="block text-xs text-slate-400">Only for the triggers ticked below, and never in quiet hours.</span>
              </span>
            </label>
            <div className="mt-3 space-y-2 pl-6">
              {TRIGGERS.map(t => (
                <label key={t.id} className={`flex cursor-pointer items-start gap-2.5 ${autoCall ? '' : 'opacity-50'}`}>
                  <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-emerald-400"
                    checked={!!triggers[t.id]} disabled={!autoCall}
                    onChange={e => setTriggers(prev => ({ ...prev, [t.id]: e.target.checked }))} />
                  <span>{t.label}
                    <span className="block text-xs text-slate-400">{t.hint}</span>
                  </span>
                </label>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-700/60 pt-3">
              <label className="flex cursor-pointer items-center gap-2">
                <input type="checkbox" className="h-4 w-4 accent-violet-400"
                  checked={quietEnabled} onChange={e => setQuietEnabled(e.target.checked)} />
                <Moon className="h-4 w-4 text-violet-300" />
                <span><b className="text-white">Quiet hours</b> — no auto-calls</span>
              </label>
              <span className="flex items-center gap-2 text-sm">
                <input type="time" aria-label="Quiet hours start" className="input !w-auto !px-2 !py-1.5"
                  value={quietStart} disabled={!quietEnabled}
                  onChange={e => setQuietStart(e.target.value)} />
                to
                <input type="time" aria-label="Quiet hours end" className="input !w-auto !px-2 !py-1.5"
                  value={quietEnd} disabled={!quietEnabled}
                  onChange={e => setQuietEnd(e.target.value)} />
              </span>
              <button className="btn-primary ml-auto !py-2 text-xs" disabled={busy !== ''}
                onClick={() => void saveSettings()}>
                {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <PhoneCall className="h-4 w-4" />}
                {busy === 'save' ? 'Saving…' : 'Save Call Me settings'}
              </button>
            </div>
          </div>

          <p className="flex gap-2 text-[13px]">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
            <span><b className="text-white">Limits &amp; privacy, Sir:</b> the free agentring plan covers
              <b> 1 phone, 10 minutes of calls and 100 messages</b> — enough for “call me” check-ins,
              not long calls. Hosted agentring routes the call through their service, so call audio
              and transcripts pass through agentring; self-hosting agentring keeps that on your own
              server instead. ULTRON itself only sends the call request with your saved key.</span>
          </p>
        </div>
      )}

      <p className="mt-3 border-t border-slate-700/50 pt-2.5 text-[11px] text-slate-500">
        agentring · Apache-2.0 ·{' '}
        <a href={AGENTRING_REPO_URL} target="_blank" rel="noreferrer"
          className="font-medium text-cyan-300 hover:underline">
          github.com/mutonby/agentring
        </a>
        {compact && <> · say “call me”, Sir</>}
      </p>
    </section>
  )
}
