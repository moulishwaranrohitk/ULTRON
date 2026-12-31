import { useCallback, useEffect, useRef, useState } from 'react'
import { AppWindow, Ban, Camera, Check, Clipboard, Cloud, Crosshair, Globe, History, Keyboard, MonitorSmartphone, MousePointer2, Pause, Play, RefreshCw, Rocket, ShieldAlert, Square, Type, X } from 'lucide-react'
import { api, errMsg } from '../api'
import type { EngineId, GeminiStatus, OperatorActionLog, OperatorLocateResult, OperatorMode, LabReport, OperatorRun, OperatorScreenshot, OperatorStatus, OpenskyStatus } from '../types'
import { PageHead, Loading, ErrorBox, Empty, fmtDate } from '../components/ui'
import OpenskyCard from '../components/OpenskyCard'

const ACTIVE = ['running', 'waiting_approval', 'paused']
const KEYS = ['enter', 'tab', 'esc', 'space', 'backspace', 'delete', 'up', 'down', 'left', 'right', 'home', 'end', 'pageup', 'pagedown', 'f5']
const HOTKEYS: { label: string; keys: string[] }[] = [
  { label: 'Ctrl+C (copy)', keys: ['ctrl', 'c'] },
  { label: 'Ctrl+V (paste)', keys: ['ctrl', 'v'] },
  { label: 'Ctrl+S (save)', keys: ['ctrl', 's'] },
  { label: 'Alt+Tab (switch window)', keys: ['alt', 'tab'] },
]
const APPS = ['notepad', 'calculator', 'paint', 'explorer', 'chrome', 'edge', 'vscode']

function fmtParams(p: unknown): string {
  if (p == null || p === '') return ''
  let s: string
  if (typeof p === 'string') { try { s = JSON.stringify(JSON.parse(p)) } catch { s = p } }
  else { try { s = JSON.stringify(p) } catch { s = String(p) } }
  return s.length > 240 ? s.slice(0, 240) + '…' : s
}
function resultText(r: unknown): string {
  if (r == null) return ''
  if (typeof r === 'string') return r.length > 300 ? r.slice(0, 300) + '…' : r
  if (typeof r === 'object') {
    const o = r as Record<string, unknown>
    for (const k of ['text', 'clipboard', 'content', 'message']) if (typeof o[k] === 'string') return resultText(o[k])
    return fmtParams(r)
  }
  return String(r)
}
function RiskBadge({ risk }: { risk?: string }) {
  if (!risk) return null
  return risk === 'risky'
    ? <span className="badge bg-rose-400/15 text-rose-300 ring-1 ring-rose-400/40">RISKY</span>
    : <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/40">SAFE</span>
}
function RunBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    running: 'bg-cyan-400/15 text-cyan-300 ring-cyan-400/40',
    waiting_approval: 'bg-amber-400/15 text-amber-300 ring-amber-400/40',
    paused: 'bg-violet-400/15 text-violet-300 ring-violet-400/40',
    completed: 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40',
    failed: 'bg-rose-400/15 text-rose-300 ring-rose-400/40',
    stopped: 'bg-slate-500/15 text-slate-300 ring-slate-500/40',
  }
  const label = status === 'waiting_approval' ? 'Waiting for approval' : status.charAt(0).toUpperCase() + status.slice(1)
  return <span className={`badge ring-1 ${map[status] || 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>{label}</span>
}
function StepBadge({ status }: { status?: string }) {
  if (!status) return null
  const s = status.toLowerCase()
  const cls = /execut|complet|done|approved/.test(s) ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40'
    : /wait|approv|propos|pending/.test(s) ? 'bg-amber-400/15 text-amber-300 ring-amber-400/40'
    : /fail|error|reject|stop/.test(s) ? 'bg-rose-400/15 text-rose-300 ring-rose-400/40'
    : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'
  return <span className={`badge ring-1 ${cls}`}>{status}</span>
}

/** Defensive step timing: only shown when the backend reports it. */
function stepDurationMs(s: { duration_ms?: number; elapsed_ms?: number; started_at?: string; finished_at?: string }): number | null {
  const direct = s.duration_ms ?? s.elapsed_ms
  if (direct != null && isFinite(direct) && direct >= 0) return direct
  if (s.started_at && s.finished_at) {
    const d = new Date(s.finished_at).getTime() - new Date(s.started_at).getTime()
    if (isFinite(d) && d >= 0) return d
  }
  return null
}
function fmtDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} s`
  const m = Math.floor(ms / 60000); const sec = Math.round((ms % 60000) / 1000)
  return `${m}m ${sec}s`
}
function isInstant(x: { direct_action?: boolean; instant?: boolean; fast_path?: boolean }): boolean {
  return !!(x.direct_action || x.instant || x.fast_path)
}
function TimingBadge({ ms, instant }: { ms: number | null; instant?: boolean }) {
  if (ms == null && !instant) return null
  return (
    <span className={`badge ring-1 ${instant ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50' : 'bg-cyan-400/10 text-cyan-200 ring-cyan-400/30'}`}
      title={instant ? 'Direct action — done instantly, no screen-control step needed' : 'Time this step took (reported by the backend)'}>
      {instant ? '⚡ Instant' : '⏱'}{ms != null ? ` ${fmtDuration(ms)}` : ''}
    </span>
  )
}

export default function Computer() {
  const [status, setStatus] = useState<OperatorStatus | null>(null)
  const [gemini, setGemini] = useState<GeminiStatus | null>(null)
  const [statusError, setStatusError] = useState('')
  const [shot, setShot] = useState<OperatorScreenshot | null>(null)
  const [shotError, setShotError] = useState(''); const [shotBusy, setShotBusy] = useState(false)
  const [autoShot, setAutoShot] = useState(false)
  const [x, setX] = useState(0); const [y, setY] = useState(0); const [hasTarget, setHasTarget] = useState(false)
  const [typeText, setTypeText] = useState(''); const [key, setKey] = useState('enter')
  const [url, setUrl] = useState(''); const [app, setApp] = useState('notepad')
  const [clipText, setClipText] = useState(''); const [clipboard, setClipboard] = useState<string | null>(null)
  const [busyAction, setBusyAction] = useState('')
  const [actionMsg, setActionMsg] = useState<{ kind: 'ok' | 'warn' | 'err'; text: string } | null>(null)
  const [pending, setPending] = useState<{ action: string; params: Record<string, unknown>; reason?: string; risk?: string } | null>(null)
  const [log, setLog] = useState<OperatorActionLog[]>([])
  const [goal, setGoal] = useState(''); const [mode, setMode] = useState<OperatorMode>('ask')
  const [maxSteps, setMaxSteps] = useState(20); const [demo, setDemo] = useState(false)
  const [run, setRun] = useState<OperatorRun | null>(null)
  const [pastRuns, setPastRuns] = useState<OperatorRun[]>([])
  const [runBusy, setRunBusy] = useState(''); const [runMsg, setRunMsg] = useState('')
  const [lab, setLab] = useState<LabReport | null>(null); const [labBusy, setLabBusy] = useState(false)
  const [lightbox, setLightbox] = useState<string | null>(null)
  const [opensky, setOpensky] = useState<OpenskyStatus | null>(null)
  const [openskyRefresh, setOpenskyRefresh] = useState(0)
  const [engineBusy, setEngineBusy] = useState('')
  const [engineMsg, setEngineMsg] = useState('')
  const [locateTarget, setLocateTarget] = useState('')
  const [locateBusy, setLocateBusy] = useState(false)
  const [locateResult, setLocateResult] = useState<OperatorLocateResult | null>(null)
  const [locateMsg, setLocateMsg] = useState('')
  const defaultsApplied = useRef(false)
  const [nowMs, setNowMs] = useState(() => Date.now())
  useEffect(() => { const id = setInterval(() => setNowMs(Date.now()), 1000); return () => clearInterval(id) }, [])

  const available = !!status?.available
  const stopped = !!status?.emergency_stopped
  const controlsDisabled = !available || stopped
  const disabledReason = !status ? 'Waiting for operator status from the backend…'
    : !available ? `Operator unavailable: ${status.reason || 'not available on this setup'}`
    : stopped ? 'Emergency stop is active — press “Reset emergency stop” above to re-enable control.' : ''

  const loadStatus = useCallback(async () => {
    try {
      const s = await api.operatorStatus(); setStatus(s); setStatusError('')
      if (s.gemini) setGemini(s.gemini)
      else api.status().then(st => setGemini(st.gemini ?? null)).catch(() => { /* banner stays honest-unknown */ })
      if (!defaultsApplied.current) {
        defaultsApplied.current = true
        if (s.default_mode === 'ask' || s.default_mode === 'auto') setMode(s.default_mode)
        if (s.default_max_steps) setMaxSteps(s.default_max_steps)
        if (!s.provider_configured) setDemo(true)
        if (s.active_run_id != null) { try { setRun(await api.run(s.active_run_id)) } catch { /* run list below still loads */ } }
        if (s.available) refreshShot()
      }
    } catch (e) { setStatusError(errMsg(e)) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const refreshShot = useCallback(async () => {
    setShotBusy(true)
    try { setShot(await api.operatorScreenshot()); setShotError('') }
    catch (e) { setShotError(errMsg(e)) } finally { setShotBusy(false) }
  }, [])
  const refreshLog = useCallback(async () => {
    try { const l = await api.operatorActions(20); setLog(Array.isArray(l) ? l : []) } catch { /* log is secondary */ }
  }, [])
  const loadRuns = useCallback(async () => {
    try { const r = await api.runs(); setPastRuns(Array.isArray(r) ? r : []) } catch { /* shown via status error */ }
  }, [])
  const loadRun = useCallback(async (id: number) => {
    try { setRun(await api.run(id)); setRunMsg('') } catch (e) { setRunMsg(errMsg(e)) }
  }, [])

  useEffect(() => { loadStatus(); loadRuns(); refreshLog() }, [loadStatus, loadRuns, refreshLog])
  useEffect(() => { const id = setInterval(loadStatus, 5000); return () => clearInterval(id) }, [loadStatus])
  useEffect(() => {
    if (!autoShot || !available) return
    const id = setInterval(refreshShot, 2000); return () => clearInterval(id)
  }, [autoShot, available, refreshShot])
  const runActive = !!run && ACTIVE.includes(run.status)
  useEffect(() => {
    if (!run || !runActive) return
    const id = setInterval(() => { loadRun(run.id) }, 1000)
    return () => clearInterval(id)
  }, [run?.id, runActive, loadRun]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (run && !runActive) loadRuns() }, [run?.status]) // eslint-disable-line react-hooks/exhaustive-deps

  const doAction = async (action: string, params: Record<string, unknown> = {}, approved = false) => {
    setBusyAction(action); setActionMsg(null)
    try {
      const r = await api.operatorAction(action, params, approved)
      if (r.status === 'needs_approval') {
        setPending({ action, params, reason: r.reason, risk: r.risk })
        setActionMsg({ kind: 'warn', text: `This action needs your approval before it runs${r.reason ? `: ${r.reason}` : '.'}` })
      } else {
        setPending(null)
        const extra = resultText(r.result)
        setActionMsg({ kind: 'ok', text: `✓ ${action} executed${extra ? ` — ${extra}` : ''}` })
        if (action === 'clipboard_get') setClipboard(extra || '(clipboard is empty)')
        refreshLog()
        if (['click', 'double_click', 'right_click', 'open_url', 'open_app', 'type_text', 'press_key', 'hotkey', 'scroll'].includes(action)) refreshShot()
      }
    } catch (e) { setActionMsg({ kind: 'err', text: errMsg(e) }) } finally { setBusyAction('') }
  }

  const onShotClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!shot) return
    const rect = e.currentTarget.getBoundingClientRect()
    const rx = Math.round(((e.clientX - rect.left) / rect.width) * shot.original_width)
    const ry = Math.round(((e.clientY - rect.top) / rect.height) * shot.original_height)
    setX(Math.max(0, Math.min(shot.original_width - 1, rx)))
    setY(Math.max(0, Math.min(shot.original_height - 1, ry)))
    setHasTarget(true)
  }

  const startRun = async () => {
    if (!goal.trim()) return
    setRunBusy('start'); setRunMsg('')
    try {
      const r = await api.createRun(goal.trim(), mode, Math.max(1, maxSteps || 1), demo)
      setRun(r); loadRuns(); loadRun(r.id)
    } catch (e) { setRunMsg(errMsg(e)) } finally { setRunBusy('') }
  }
  const runCmd = async (name: string, fn: (id: number) => Promise<OperatorRun>) => {
    if (!run) return
    setRunBusy(name); setRunMsg('')
    try { setRun(await fn(run.id)); loadRuns() } catch (e) { setRunMsg(errMsg(e)) } finally { setRunBusy('') }
  }
  const bigStop = async () => {
    setRunBusy('stop'); setRunMsg('')
    const errs: string[] = []
    try { await api.operatorStop() } catch (e) { errs.push(errMsg(e)) }
    if (run && ACTIVE.includes(run.status)) { try { setRun(await api.stopRun(run.id)) } catch (e) { errs.push(errMsg(e)) } }
    if (errs.length) setRunMsg(errs.join(' · ')); else setRunMsg('STOP sent — emergency stop is now active. Reset it above when you want control back.')
    loadStatus(); loadRuns(); if (run) loadRun(run.id)
    setRunBusy('')
  }
  const resetStop = async () => {
    setRunBusy('reset')
    try { await api.operatorResetStop(); setRunMsg('Emergency stop reset — control re-enabled.') }
    catch (e) { setRunMsg(errMsg(e)) } finally { setRunBusy(''); loadStatus() }
  }

  const steps = run?.steps || []
  const proposed = run?.status === 'waiting_approval'
    ? [...steps].reverse().find(s => /wait|approv|propos|pending/i.test(s.status || '')) || steps[steps.length - 1]
    : undefined
  const switchEngine = async (engine: EngineId) => {
    if (engineBusy) return
    setEngineBusy(engine); setEngineMsg('')
    try {
      const r = await api.openskySwitch(engine)
      setEngineMsg(r.reply || (engine === 'opensky'
        ? 'Skydive Mode is active, Sir. Press Ctrl+Space and talk to Opensky.'
        : 'Back to ULTRON, Sir. ULTRON Operator is your engine again.'))
    } catch (e) { setEngineMsg(`Could not switch engine, Sir: ${errMsg(e)}`) }
    finally { setEngineBusy(''); setOpenskyRefresh(n => n + 1) }
  }
  const pointTo = async () => {
    const target = locateTarget.trim()
    if (!target || locateBusy) return
    setLocateBusy(true); setLocateMsg(''); setLocateResult(null)
    try {
      const r = await api.operatorLocate(target, true)
      setLocateResult(r)
      if (isFinite(r.x) && isFinite(r.y)) { setX(Math.round(r.x)); setY(Math.round(r.y)); setHasTarget(true) }
      refreshShot()
    } catch (e) { setLocateMsg(`Could not point to that, Sir: ${errMsg(e)}`) }
    finally { setLocateBusy(false) }
  }
  const targetBtn = (label: string, action: string, params: Record<string, unknown> = {}) =>
    <button className="btn-ghost" disabled={controlsDisabled || !hasTarget || busyAction !== ''}
      title={controlsDisabled ? disabledReason : !hasTarget ? 'Click the screenshot first to pick a spot' : `${label} at (${x}, ${y})`}
      onClick={() => doAction(action, { x, y, ...params })}>{label}</button>

  return <div>
    <PageHead title="Operator" sub="ULTRON can see your screen and — only with your approval — move the mouse, type, and do tasks for you."/>
    {statusError && <div className="mb-4"><ErrorBox msg={`Backend offline or operator API unreachable — ${statusError}\nStart the backend from the ULTRON folder, then this page will connect automatically.`}/></div>}

    {/* ---- Status banner ---- */}
    <div className="glass p-5">
      {status === null && !statusError ? <Loading label="Checking operator status…"/> : status && <>
        <div className="flex flex-wrap items-center gap-2.5">
          <MonitorSmartphone className="h-5 w-5 text-cyan-300"/>
          <span className={`h-2.5 w-2.5 rounded-full ${available ? 'bg-emerald-400 pulse-dot' : 'bg-rose-400'}`}/>
          <span className="font-semibold text-white">{available ? 'Operator available' : 'Operator unavailable'}</span>
          {status.mock && <span className="badge bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/40">MOCK — test screen, not your real desktop</span>}
          {status.provider === 'ultron-brain'
            ? (status.brain?.state === 'running' && status.brain?.running_model === status.vision_model
              ? <span className="badge bg-cyan-400/15 text-cyan-300 ring-1 ring-cyan-400/40">ULTRON BRAIN VISION RUNNING</span>
              : <span className="badge bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/40">BRAIN NOT READY FOR VISION — download/start Qwen2.5-VL on the Brain page</span>)
            : status.provider_configured
            ? <span className={`badge ring-1 ${status.operator_cloud ? 'bg-amber-400/15 text-amber-300 ring-amber-400/40' : 'bg-cyan-400/15 text-cyan-300 ring-cyan-400/40'}`}>{status.operator_cloud ? 'CLOUD VISION CONNECTED' : 'AI MODEL CONNECTED'}</span>
            : <span className="badge bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/40">DEMO PLANNER ONLY — Operator provider not configured</span>}
          {stopped && <span className="badge bg-rose-500/20 text-rose-200 ring-1 ring-rose-400/60">EMERGENCY STOPPED</span>}
          <span className="ml-auto flex gap-2">
            {available && !stopped && <button className="btn-danger" disabled={runBusy !== ''} title="Immediately stop all computer control" onClick={bigStop}><Square className="h-4 w-4"/>Emergency stop</button>}
            {stopped && <button className="btn-primary" disabled={runBusy !== ''} onClick={resetStop}><Check className="h-4 w-4"/>Reset emergency stop</button>}
          </span>
        </div>
        <div className="mt-3 grid gap-2 text-sm text-slate-300 sm:grid-cols-2 xl:grid-cols-5">
          <div><span className="text-slate-500">Screen: </span>{status.screen ? `${status.screen.width} × ${status.screen.height}` : 'unknown'}</div>
          <div><span className="text-slate-500">Operator provider: </span>{status.operator_provider_name || status.provider || '—'}{status.operator_cloud ? ' · cloud' : ' · local'}</div>
          <div><span className="text-slate-500">Vision model: </span>{status.vision_model || '—'}</div>
          <div><span className="text-slate-500">Chat provider: </span>{status.chat_provider || '—'}{status.chat_model ? ` · ${status.chat_model}` : ''}</div>
          <div><span className="text-slate-500">Failsafe: </span>{status.failsafe ? 'on (mouse to top-left corner aborts)' : 'off'}</div>
        </div>
        {status.operator_cloud && (
          <div className="mt-4 flex gap-3 rounded-xl border border-amber-400/50 bg-amber-400/10 px-4 py-3 text-sm leading-relaxed text-amber-100">
            <Cloud className="mt-0.5 h-5 w-5 shrink-0" />
            <p>
              <b>Cloud Operator privacy, Sir:</b> when you start a non-demo run,
              each planning screenshot (resized to 1280px JPEG) plus your goal
              and recent step context will be sent to
              {' '}{status.operator_provider_name || status.provider}
              {status.vision_model ? ` (${status.vision_model})` : ''}.
              Chat can stay local, but these screenshots leave this PC.
              For fully private vision, set Operator provider to ULTRON Brain in Settings.
            </p>
          </div>
        )}
        {(status.operator_provider === 'gemini' || status.provider === 'gemini' || gemini) && (() => {
          const last = gemini?.last_test
          const keySaved = gemini?.key_saved ?? status.operator_provider_configured ?? status.provider_configured
          const ready = !!last?.ok
          const failed = !!last && !last.ok
          return (
            <div className={`mt-4 flex gap-3 rounded-xl border px-4 py-3 text-sm leading-relaxed ${ready ? 'border-emerald-400/50 bg-emerald-400/10 text-emerald-100' : failed ? 'border-rose-400/50 bg-rose-400/10 text-rose-100' : 'border-amber-400/50 bg-amber-400/10 text-amber-100'}`}>
              <Cloud className="mt-0.5 h-5 w-5 shrink-0" />
              <p>
                <b>Gemini Operator: {ready ? 'ready ✓' : failed ? 'last test FAILED ✗' : 'not tested yet'}.</b>{' '}
                Key saved: {keySaved == null ? 'unknown' : keySaved ? 'Yes' : 'No'}
                {(gemini?.operator_model || status.vision_model) ? <> · model <span className="font-mono">{gemini?.operator_model || status.vision_model}</span></> : null}
                {last?.tested_at ? <> · last tested {fmtDate(last.tested_at)}</> : null}
                {last && (last.text_ok != null || last.vision_ok != null)
                  ? <> · Text: {last.text_ok == null ? 'not reported' : last.text_ok ? 'pass ✓' : 'FAIL ✗'} · Vision: {last.vision_ok == null ? 'not reported' : last.vision_ok ? 'pass ✓' : 'FAIL ✗'}</> : null}
                {last?.message ? <span className="mt-1 block">{last.message}</span> : null}
                {last?.hint ? <span className="mt-1 block">Hint: {last.hint}</span> : null}
                {!last && <span className="mt-1 block">Open Settings and press “Test Gemini” before your first goal, Sir — it checks text and vision separately.</span>}
                {!keySaved && keySaved !== undefined && <span className="mt-1 block">No key saved: run <span className="font-mono">setup-gemini.bat</span>, restart the backend, then test in Settings. Until then runs are DEMO planner only.</span>}
              </p>
            </div>
          )
        })()}
        {!available && status.reason && <p className="mt-3 text-sm text-amber-200">{status.reason} Controls below stay disabled until this is fixed — nothing here is faked.</p>}
        {available && status.reason && <p className="mt-3 text-sm text-slate-400">{status.reason}</p>}
        {status.active_run_id != null && run?.id !== status.active_run_id &&
          <button className="mt-3 text-sm font-medium text-cyan-300 hover:underline" onClick={() => loadRun(status.active_run_id!)}>A run is active (#{status.active_run_id}) — view it ↓</button>}
      </>}
    </div>

    {/* ---- Engine choice: ULTRON Operator vs Opensky Skydive Mode ---- */}
    <div className="glass hud-panel mt-5 p-5">
      <h2 className="flex flex-wrap items-center gap-2 font-semibold text-white">
        <Rocket className="h-5 w-5 text-violet-300" />Choose your engine, Sir
        <span className={`badge ring-1 ${opensky?.active_engine === 'opensky'
          ? 'bg-violet-400/20 text-violet-100 ring-violet-400/60'
          : opensky?.active_engine === 'ultron'
            ? 'bg-cyan-400/15 text-cyan-200 ring-cyan-400/50'
            : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
          {opensky?.active_engine === 'opensky' ? 'Skydive Mode active'
            : opensky?.active_engine === 'ultron' ? 'ULTRON active'
            : 'Engine checking…'}
        </span>
      </h2>
      <p className="mt-1 text-sm text-slate-400">
        Two engines, one PC. ULTRON is your main assistant; Opensky is an extra
        fast live-voice engine. Switching never removes the other one.
      </p>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <div className={`rounded-2xl border p-4 ${opensky?.active_engine === 'ultron'
          ? 'border-cyan-400/60 bg-cyan-400/10' : 'border-slate-700/70 bg-slate-950/50'}`}>
          <div className="flex flex-wrap items-center gap-2">
            <MonitorSmartphone className="h-5 w-5 text-cyan-300" />
            <span className="font-semibold text-white">ULTRON Operator</span>
            {opensky?.active_engine === 'ultron' &&
              <span className="badge bg-cyan-400/20 text-cyan-100 ring-1 ring-cyan-400/60">ACTIVE</span>}
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-300">
            Tamil, Tanglish and English, your memory, the desktop pet, wake words
            (“Hey Ultron”, “Daddy is home”) and step-by-step approvals — all here, Sir.
          </p>
          <button className="btn-ghost mt-3 !py-2 text-xs"
            disabled={engineBusy !== '' || opensky?.active_engine === 'ultron' || !opensky}
            title={!opensky ? 'Waiting for engine status from the backend'
              : opensky.active_engine === 'ultron' ? 'ULTRON is already the active engine'
              : 'Make ULTRON the active engine again'}
            onClick={() => void switchEngine('ultron')}>
            <Check className="h-4 w-4" />
            {engineBusy === 'ultron' ? 'Switching…' : opensky?.active_engine === 'ultron' ? 'ULTRON is active' : 'Back to ULTRON'}
          </button>
        </div>
        <div className={`rounded-2xl border p-4 ${opensky?.active_engine === 'opensky'
          ? 'border-violet-400/60 bg-violet-400/10' : 'border-slate-700/70 bg-slate-950/50'}`}>
          <div className="flex flex-wrap items-center gap-2">
            <Rocket className="h-5 w-5 text-violet-300" />
            <span className="font-semibold text-white">Opensky · Skydive Mode</span>
            {opensky?.active_engine === 'opensky' &&
              <span className="badge bg-violet-400/20 text-violet-100 ring-1 ring-violet-400/60">ACTIVE</span>}
            {opensky && !opensky.installed &&
              <span className="badge bg-slate-400/15 text-slate-300 ring-1 ring-slate-400/40">NOT INSTALLED</span>}
            {opensky?.running &&
              <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/50">RUNNING</span>}
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-300">
            Press <b className="text-violet-200">Ctrl+Space</b>, talk, and it works on your
            screen live — the fastest voice control. Separate app, separate setup, Sir.
          </p>
          <button className="btn-primary mt-3 !py-2 text-xs"
            disabled={engineBusy !== '' || !opensky?.installed || opensky?.active_engine === 'opensky'}
            title={!opensky ? 'Waiting for engine status from the backend'
              : !opensky.installed ? 'Install Opensky first, Sir — Check latest → Download → Install in the card below'
              : opensky.active_engine === 'opensky' ? 'Skydive Mode is already active — press Ctrl+Space'
              : 'Make Opensky the active engine'}
            onClick={() => void switchEngine('opensky')}>
            <Rocket className="h-4 w-4" />
            {engineBusy === 'opensky' ? 'Switching…'
              : opensky?.active_engine === 'opensky' ? 'Skydive Mode is active'
              : opensky?.installed ? 'Switch to Skydive Mode' : 'Install Opensky below first'}
          </button>
        </div>
      </div>
      {engineMsg && <p className="mt-3 rounded-xl border border-cyan-400/30 bg-cyan-400/10 px-4 py-3 text-sm text-cyan-100">{engineMsg}</p>}

      <div className="mt-5 overflow-x-auto">
        <table className="w-full min-w-[560px] border-collapse text-left text-sm">
          <caption className="pb-2 text-left text-xs font-semibold uppercase tracking-wider text-slate-400">
            Honest comparison, Sir
          </caption>
          <thead>
            <tr className="border-b border-slate-700/70 text-slate-300">
              <th scope="col" className="py-2 pr-3 font-semibold"></th>
              <th scope="col" className="py-2 pr-3 font-semibold text-cyan-200">ULTRON Operator</th>
              <th scope="col" className="py-2 font-semibold text-violet-200">Opensky Skydive Mode</th>
            </tr>
          </thead>
          <tbody className="text-slate-300">
            {[
              ['Live voice speed',
               'Step-by-step: screenshot → plan → act. Careful, slower; instant for direct commands like “chrome open pannu”.',
               'Live voice bar (Ctrl+Space): talk and it acts while you watch. Fastest for “do this on screen” tasks.'],
              ['Tamil / Tanglish, memory, pet',
               'Yes — Tamil, Tanglish, “Sir”, your memory, desktop pet and wake words all live here.',
               'No ULTRON layer — separate app without your ULTRON memory, pet or Tanglish commands.'],
              ['Privacy',
               'Local Brain keeps screenshots on this PC. Gemini/cloud Operator sends planning screenshots to that provider.',
               'Your choice inside Opensky: ChatGPT sign-in or Gemini Live sends voice + screen to that provider during a session; local model (about 1.9 GB) stays private on this PC.'],
              ['Cost',
               'Free local Brain. Cloud Operator uses your own API key / free tier — subscriptions are separate.',
               'ChatGPT sign-in counts toward your ChatGPT plan; Gemini uses your API key; local model is free after the download. Auto-updates are about 130–190 MB.'],
              ['Control & approvals',
               'Ask-every-step or Auto with risky-step approvals, red STOP, emergency stop, failsafe corner.',
               'Asks approval before risky actions; Stop / Esc halts it. Read approvals before you accept, Sir.'],
            ].map(([row, ultron, openskyCell]) => (
              <tr key={row} className="border-b border-slate-800/80 align-top">
                <th scope="row" className="py-2.5 pr-3 font-semibold text-slate-200">{row}</th>
                <td className="py-2.5 pr-3 leading-relaxed">{ultron}</td>
                <td className="py-2.5 leading-relaxed">{openskyCell}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
    <div className="mt-5">
      <OpenskyCard variant="full" onStatus={setOpensky} refreshSignal={openskyRefresh} />
    </div>

    {/* ---- Live screenshot ---- */}
    <div className="glass mt-5 p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="flex items-center gap-2 font-semibold text-white"><Camera className="h-5 w-5 text-cyan-300"/>Live screen</h2>
        <span className="ml-auto flex flex-wrap items-center gap-3">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-300">
            <input type="checkbox" className="h-4 w-4 accent-cyan-400" checked={autoShot} disabled={!available}
              onChange={e => setAutoShot(e.target.checked)}/>Auto-refresh every 2s</label>
          <button className="btn-primary" disabled={!available || shotBusy} title={available ? 'Capture a fresh screenshot' : disabledReason} onClick={refreshShot}>
            <RefreshCw className={`h-4 w-4 ${shotBusy ? 'animate-spin' : ''}`}/>{shotBusy ? 'Capturing…' : 'Refresh screenshot'}</button>
        </span>
      </div>
      {shotError && <div className="mt-4"><ErrorBox msg={shotError}/></div>}
      {shot ? <>
        <div className="relative mt-4 cursor-crosshair select-none overflow-hidden rounded-xl border border-slate-700/60" onClick={onShotClick}
          title="Click to pick a target spot">
          <img src={`data:image/${shot.format || 'png'};base64,${shot.image_base64}`} alt="Screenshot of the screen ULTRON can control" className="block w-full" draggable={false}/>
          {hasTarget && <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-1/2"
            style={{ left: `${(x / shot.original_width) * 100}%`, top: `${(y / shot.original_height) * 100}%` }}>
            <Crosshair className="h-7 w-7 text-rose-400 drop-shadow-[0_0_6px_rgba(244,63,94,0.9)]"/></div>}
        </div>
        <p className="mt-2 text-xs text-slate-500">
          Preview {shot.width}×{shot.height} of the {status?.mock ? 'mock test screen' : 'real screen'} {shot.original_width}×{shot.original_height}.
          Click the picture to pick a spot — coordinates are converted to real screen pixels.
          {hasTarget && <span className="text-cyan-300"> Target: ({x}, {y})</span>}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          {targetBtn('Move mouse there', 'mouse_move')}
          {targetBtn('Click there', 'click', { button: 'left', clicks: 1 })}
          {targetBtn('Double-click there', 'double_click')}
          {targetBtn('Right-click there', 'right_click')}
        </div>
      </> : !shotError && <div className="mt-4"><Empty msg={available ? 'No screenshot yet — press “Refresh screenshot”.' : 'Screenshot unavailable until the operator is available (see status above).'}/></div>}

      {/* Point-to: vision locate, mouse move only */}
      <div className="mt-5 border-t border-slate-800/80 pt-4">
        <label className="label" htmlFor="locate-target">Point to… (ULTRON finds it on screen)</label>
        <div className="flex gap-2">
          <input id="locate-target" className="input" placeholder="e.g. the Chrome icon, the search box, the blue Save button"
            value={locateTarget} disabled={controlsDisabled || locateBusy}
            onChange={e => setLocateTarget(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && locateTarget.trim() && !controlsDisabled) void pointTo() }}/>
          <button className="btn-primary shrink-0" disabled={controlsDisabled || !locateTarget.trim() || locateBusy}
            title={controlsDisabled ? disabledReason : 'ULTRON looks at the screen, finds it, and moves the mouse there — no click'}
            onClick={() => void pointTo()}>
            {locateBusy ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Crosshair className="h-4 w-4" />}
            {locateBusy ? 'Looking…' : 'Point to it'}
          </button>
        </div>
        <p className="mt-1.5 text-xs text-slate-500">
          Mouse moved only, no click — approve click separately, Sir.
          {status?.operator_cloud
            ? ` A screenshot goes to ${status.operator_provider_name || status.provider || 'the cloud Operator'} to find it.`
            : ' Vision stays on this PC with the local Operator.'}
        </p>
        {locateMsg && <p className="mt-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-200">{locateMsg}</p>}
        {locateResult && (
          <div className="mt-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-sm text-emerald-100">
            <b>Found it, Sir</b> — mouse is now at ({Math.round(locateResult.x)}, {Math.round(locateResult.y)}).
            {locateResult.provider || locateResult.model
              ? <span className="text-emerald-200/80"> Found by {locateResult.provider || 'Operator'}{locateResult.model ? ` / ${locateResult.model}` : ''}.</span> : null}
            {locateResult.thought && <span className="mt-1 block text-emerald-200/90">{locateResult.thought}</span>}
            <span className="mt-1 block text-xs text-emerald-200/80">
              No click was made. The target above is set to this spot — press “Click there” only if it looks right.
            </span>
          </div>
        )}
      </div>
    </div>

    {/* ---- Manual controls ---- */}
    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><MousePointer2 className="h-5 w-5 text-cyan-300"/>Manual controls</h2>
      <p className="mt-1 text-sm text-slate-400">Every button really does the action on {status?.mock ? 'the mock test screen' : 'your computer'}. Risky actions ask for approval first.</p>
      {controlsDisabled && status && <p className="mt-2 text-sm text-amber-200">{disabledReason}</p>}
      {actionMsg && <div className={`mt-4 rounded-xl border px-4 py-3 text-sm ${actionMsg.kind === 'ok' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200' : actionMsg.kind === 'warn' ? 'border-amber-500/30 bg-amber-500/10 text-amber-200' : 'border-rose-500/30 bg-rose-500/10 text-rose-200'}`}>{actionMsg.text}</div>}
      {pending && <div className="mt-4 rounded-xl border border-amber-400/50 bg-amber-400/10 p-4">
        <div className="flex flex-wrap items-center gap-2 font-semibold text-amber-100"><ShieldAlert className="h-5 w-5"/>Approval needed <RiskBadge risk={pending.risk}/></div>
        <p className="mt-2 text-sm text-amber-100/90">ULTRON wants to run <span className="font-mono text-cyan-200">{pending.action}</span>
          {fmtParams(pending.params) && <span className="font-mono text-slate-300"> {fmtParams(pending.params)}</span>}</p>
        {pending.reason && <p className="mt-1 text-sm text-amber-200">{pending.reason}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <button className="btn-primary" disabled={busyAction !== ''} onClick={() => doAction(pending.action, pending.params, true)}><Check className="h-4 w-4"/>Approve &amp; run</button>
          <button className="btn-ghost" disabled={busyAction !== ''} onClick={() => { setPending(null); setActionMsg({ kind: 'warn', text: 'Cancelled — nothing was run.' }) }}><Ban className="h-4 w-4"/>Cancel</button>
        </div>
      </div>}

      <div className="mt-5 grid gap-5 md:grid-cols-2">
        <div>
          <label className="label">Mouse position (real screen pixels)</label>
          <div className="flex gap-2">
            <input type="number" className="input" aria-label="X coordinate" value={x} disabled={controlsDisabled}
              onChange={e => { setX(Number(e.target.value) || 0); setHasTarget(true) }}/>
            <input type="number" className="input" aria-label="Y coordinate" value={y} disabled={controlsDisabled}
              onChange={e => { setY(Number(e.target.value) || 0); setHasTarget(true) }}/>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            <button className="btn-ghost" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('mouse_move', { x, y })}>Move</button>
            <button className="btn-ghost" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('click', { x, y, button: 'left', clicks: 1 })}>Click</button>
            <button className="btn-ghost" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('double_click', { x, y })}>Double-click</button>
            <button className="btn-ghost" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('right_click', { x, y })}>Right-click</button>
            <button className="btn-ghost" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('scroll', { amount: 5 })}>Scroll up</button>
            <button className="btn-ghost" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('scroll', { amount: -5 })}>Scroll down</button>
          </div>
        </div>
        <div>
          <label className="label">Type text (into the focused app)</label>
          <div className="flex gap-2">
            <input className="input" placeholder="Text to type…" value={typeText} disabled={controlsDisabled} onChange={e => setTypeText(e.target.value)}/>
            <button className="btn-primary shrink-0" disabled={controlsDisabled || !typeText || busyAction !== ''} title={disabledReason} onClick={() => doAction('type_text', { text: typeText })}><Type className="h-4 w-4"/>Type</button>
          </div>
          <label className="label mt-4">Press a key</label>
          <div className="flex gap-2">
            <select className="input" value={key} disabled={controlsDisabled} onChange={e => setKey(e.target.value)}>
              {KEYS.map(k => <option key={k} value={k}>{k}</option>)}
            </select>
            <button className="btn-primary shrink-0" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('press_key', { key })}><Keyboard className="h-4 w-4"/>Press</button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            {HOTKEYS.map(h => <button key={h.label} className="btn-ghost" disabled={controlsDisabled || busyAction !== ''} title={disabledReason}
              onClick={() => doAction('hotkey', { keys: h.keys })}>{h.label}</button>)}
          </div>
        </div>
        <div>
          <label className="label">Open a website</label>
          <div className="flex gap-2">
            <input className="input" placeholder="e.g. youtube.com" value={url} disabled={controlsDisabled} onChange={e => setUrl(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && url.trim() && !controlsDisabled) doAction('open_url', { url: /^https?:\/\//i.test(url.trim()) ? url.trim() : `https://${url.trim()}` }) }}/>
            <button className="btn-primary shrink-0" disabled={controlsDisabled || !url.trim() || busyAction !== ''} title={disabledReason}
              onClick={() => doAction('open_url', { url: /^https?:\/\//i.test(url.trim()) ? url.trim() : `https://${url.trim()}` })}><Globe className="h-4 w-4"/>Open URL</button>
          </div>
          <label className="label mt-4">Open an app</label>
          <div className="flex gap-2">
            <select className="input" value={app} disabled={controlsDisabled} onChange={e => setApp(e.target.value)}>
              {APPS.map(a => <option key={a} value={a}>{a}</option>)}
            </select>
            <button className="btn-primary shrink-0" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('open_app', { app })}><AppWindow className="h-4 w-4"/>Open app</button>
          </div>
        </div>
        <div>
          <label className="label">Clipboard</label>
          <div className="flex gap-2">
            <input className="input" placeholder="Text to copy to clipboard…" value={clipText} disabled={controlsDisabled} onChange={e => setClipText(e.target.value)}/>
            <button className="btn-ghost shrink-0" disabled={controlsDisabled || !clipText || busyAction !== ''} title={disabledReason} onClick={() => doAction('clipboard_set', { text: clipText })}>Set clipboard</button>
            <button className="btn-ghost shrink-0" disabled={controlsDisabled || busyAction !== ''} title={disabledReason} onClick={() => doAction('clipboard_get')}><Clipboard className="h-4 w-4"/>Get clipboard</button>
          </div>
          {clipboard !== null && <div className="mt-2 max-h-28 overflow-auto whitespace-pre-wrap break-words rounded-xl border border-slate-700/60 bg-slate-950/60 px-3.5 py-2.5 font-mono text-[13px] text-slate-200">{clipboard}</div>}
        </div>
      </div>

      {!!log.length && <div className="mt-6 border-t border-slate-800/80 pt-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-300"><History className="h-4 w-4 text-violet-300"/>Recent operator actions
          <button className="ml-auto text-xs font-medium text-cyan-300 hover:underline" onClick={refreshLog}>Refresh</button></div>
        <ul className="mt-2 max-h-48 space-y-1.5 overflow-auto text-[13px]">
          {log.map(a => <li key={a.id} className="flex flex-wrap items-center gap-2 text-slate-400">
            <span className="font-mono text-slate-200">{a.action}</span>
            {fmtParams(a.params) && <span className="max-w-full truncate font-mono text-xs">{fmtParams(a.params)}</span>}
            <RiskBadge risk={a.risk}/><StepBadge status={a.status}/>
            <TimingBadge ms={stepDurationMs(a)} instant={isInstant(a)} />
            {a.narration && <span className="w-full text-xs italic text-cyan-200/80">ULTRON: {a.narration}</span>}
            <span className="ml-auto text-xs text-slate-600">{fmtDate(a.created_at)}</span>
          </li>)}
        </ul>
      </div>}
    </div>


    {/* ---- Safe Lab (v0.6.1, NOCA-inspired dry-run) ---- */}
    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><ShieldAlert className="h-5 w-5 text-emerald-300"/>Safe Lab — try it first, Sir</h2>
      <p className="mt-1 text-sm text-slate-400">Plan → Act (simulated) → Check. Nothing moves, types or launches. You get a Lab Report with risks and approvals, then choose Run for real.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn-primary" disabled={!goal.trim() || labBusy} onClick={async () => { setLabBusy(true); try { setLab(await api.labReport(goal.trim())) } catch (e) { setRunMsg(errMsg(e)) } finally { setLabBusy(false) } }}>
          {labBusy ? 'Checking…' : 'Try in Safe Lab'}</button>
        <span className="self-center text-sm text-slate-500">Uses the goal box below · or say “lab mode. open chrome”</span>
      </div>
      {lab && <div className="mt-4 rounded-2xl border border-emerald-400/30 bg-emerald-400/5 p-4">
        <div className="flex flex-wrap items-center gap-2 font-semibold text-white">Lab Report
          <span className={`badge ring-1 ${lab.verdict === 'blocked' ? 'bg-rose-400/15 text-rose-300 ring-rose-400/40' : lab.verdict === 'ask-first' ? 'bg-amber-400/15 text-amber-300 ring-amber-400/40' : 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40'}`}>{lab.verdict}</span>
          <span className="text-xs text-slate-400">dry-run · nothing executed</span></div>
        <ol className="mt-3 space-y-1.5 text-sm text-slate-300">
          {lab.steps.map(st => <li key={st.idx}><span className="font-mono text-slate-500">{st.idx}. [{st.phase}]</span> {st.thought} <RiskBadge risk={st.risk}/></li>)}
        </ol>
        <p className="mt-3 text-sm text-slate-200">{lab.summary}</p>
        {!!lab.approvals_needed.length && <p className="mt-1 text-sm text-amber-200">Approvals in a real run: {lab.approvals_needed.map(a => `#${a.idx} ${a.action}`).join(', ')}</p>}
        {lab.can_run_for_real && <button className="btn-primary mt-3" disabled={controlsDisabled || runActive || runBusy !== ''} onClick={startRun}><Play className="h-4 w-4"/>Run for real (Ask mode)</button>}
      </div>}
    </div>

    {/* ---- Autonomous run ---- */}
    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><Play className="h-5 w-5 text-violet-300"/>Autonomous run — ULTRON operates the computer</h2>
      <p className="mt-1 text-sm text-slate-400">Give a goal. ULTRON looks at the screen, plans one step at a time, and acts — pausing for your approval as chosen below.</p>
      {status && !status.provider_configured && <div className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
        Operator provider <b>{status.operator_provider_name || status.provider || '—'}</b> is not configured yet, so runs use the <b>demo planner</b> (a scripted test, not real AI).
        {status.operator_provider === 'gemini'
          ? <> Run <span className="font-mono">setup-gemini.bat</span>, restart the backend, then Settings → Test Operator provider. Gemini Premium is separate from the free AI Studio API key.</>
          : <> Download/start the free built-in brain on the <b>ULTRON Brain</b> page for local vision, or choose Gemini in Settings for fast cloud vision.</>}
      </div>}
      <label className="label mt-4">Goal</label>
      <textarea className="input min-h-[64px] resize-y" placeholder="Tell ULTRON what to do on this computer… e.g. Open Notepad and type hello"
        value={goal} disabled={controlsDisabled || runActive} onChange={e => setGoal(e.target.value)}/>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <button type="button" disabled={controlsDisabled || runActive} onClick={() => setMode('ask')}
          className={`rounded-xl border p-3.5 text-left transition disabled:opacity-40 ${mode === 'ask' ? 'border-cyan-400/60 bg-cyan-400/10' : 'border-slate-700/70 bg-slate-900/50 hover:border-cyan-400/30'}`}>
          <span className="font-semibold text-white">Ask every step</span>
          <span className="mt-1 block text-sm text-slate-400">ULTRON shows each step and waits for your Approve before doing it. Safest — recommended.</span>
        </button>
        <button type="button" disabled={controlsDisabled || runActive} onClick={() => setMode('auto')}
          className={`rounded-xl border p-3.5 text-left transition disabled:opacity-40 ${mode === 'auto' ? 'border-violet-400/60 bg-violet-400/10' : 'border-slate-700/70 bg-slate-900/50 hover:border-violet-400/30'}`}>
          <span className="font-semibold text-white">Auto</span>
          <span className="mt-1 block text-sm text-slate-400">ULTRON does safe steps by itself and pauses only for risky ones (deleting, sending, passwords…). Faster, less control.</span>
        </button>
      </div>
      <div className="mt-4 flex flex-wrap items-end gap-4">
        <div><label className="label">Max steps</label>
          <input type="number" min={1} max={100} className="input w-28" value={maxSteps} disabled={controlsDisabled || runActive}
            onChange={e => setMaxSteps(Math.max(1, Math.min(100, Number(e.target.value) || 1)))}/></div>
        <label className="flex max-w-md cursor-pointer items-start gap-2 pb-2 text-sm text-slate-300">
          <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-amber-400" checked={demo}
            disabled={controlsDisabled || runActive || status?.demo_available === false} onChange={e => setDemo(e.target.checked)}/>
          <span>Demo planner (scripted test — NOT real AI; use to verify control works before adding a model)
          {status?.demo_available === false && <span className="block text-xs text-slate-500">Demo planner not available on this backend.</span>}</span>
        </label>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        {!runActive && <button className="btn-primary !px-5 !py-2.5" disabled={controlsDisabled || !goal.trim() || runBusy !== ''} title={disabledReason} onClick={startRun}>
          <Play className="h-4 w-4"/>{runBusy === 'start' ? 'Starting…' : 'Start run'}</button>}
        {runActive && <>
          {run?.status === 'paused'
            ? <button className="btn-primary" disabled={runBusy !== ''} onClick={() => runCmd('resume', api.resumeRun)}><Play className="h-4 w-4"/>Resume</button>
            : <button className="btn-ghost" disabled={runBusy !== ''} onClick={() => runCmd('pause', api.pauseRun)}><Pause className="h-4 w-4"/>Pause</button>}
          <button className="btn !border-2 !border-rose-400 bg-rose-600 px-6 py-2.5 text-base font-extrabold tracking-wide text-white shadow-[0_0_24px_rgba(244,63,94,0.45)] hover:bg-rose-500"
            disabled={runBusy !== ''} onClick={bigStop}><Square className="h-5 w-5 fill-current"/>STOP</button>
          <span className="text-sm text-slate-400">STOP halts the run and switches on the emergency stop.</span>
        </>}
      </div>
      {controlsDisabled && status && <p className="mt-2 text-sm text-amber-200">{disabledReason}</p>}
      {runMsg && <p className="mt-3 text-sm text-slate-300">{runMsg}</p>}

      {/* Approval card */}
      {run?.status === 'waiting_approval' && <div className="mt-5 rounded-2xl border-2 border-amber-400/60 bg-amber-400/10 p-4">
        <div className="flex flex-wrap items-center gap-2 font-semibold text-amber-100"><ShieldAlert className="h-5 w-5"/>ULTRON is waiting for your approval
          {proposed && <RiskBadge risk={proposed.risk}/>}</div>
        {proposed ? <>
          {proposed.narration && <p className="mt-2 text-sm italic text-cyan-100">ULTRON: {proposed.narration}</p>}
          {proposed.thought && proposed.thought !== proposed.narration && <p className="mt-2 text-sm text-slate-200"><span className="text-slate-400">Plan: </span>{proposed.thought}</p>}
          <p className="mt-1 text-sm text-slate-200"><span className="text-slate-400">Next action: </span>
            <span className="font-mono text-cyan-200">{proposed.action || '—'}</span>
            {fmtParams(proposed.params) && <span className="font-mono text-slate-300"> {fmtParams(proposed.params)}</span>}</p>
          {proposed.risk_reason && <p className="mt-1 text-sm text-amber-200">{proposed.risk_reason}</p>}
          {proposed.screenshot_b64 && <img src={`data:image/jpeg;base64,${proposed.screenshot_b64}`} alt="Screen ULTRON is looking at for this step"
            className="mt-3 max-h-72 w-full cursor-zoom-in rounded-xl border border-slate-700/60 object-contain bg-slate-950/60"
            onClick={() => setLightbox(`data:image/jpeg;base64,${proposed.screenshot_b64}`)}/>}
        </> : <p className="mt-2 text-sm text-slate-300">Loading the proposed step…</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <button className="btn-primary !px-5" disabled={runBusy !== ''} onClick={() => runCmd('approve', api.approveRun)}><Check className="h-4 w-4"/>Approve step</button>
          <button className="btn-danger" disabled={runBusy !== ''} onClick={() => runCmd('reject', api.rejectRun)}><Ban className="h-4 w-4"/>Reject step</button>
        </div>
      </div>}

      {/* Current / selected run + timeline */}
      {run && <div className="mt-5 border-t border-slate-800/80 pt-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-white">Run #{run.id}</span><RunBadge status={run.status}/>
          {run.demo && <span className="badge bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/40">DEMO</span>}
          <span className="text-sm text-slate-400">{run.mode === 'auto' ? 'Auto' : 'Ask every step'} · step {run.step_count ?? steps.length}{run.max_steps ? ` / ${run.max_steps}` : ''}
            {run.provider ? ` · ${run.provider}${run.model ? ` / ${run.model}` : ''}` : ''}</span>
          <button className="ml-auto text-xs font-medium text-cyan-300 hover:underline" onClick={() => loadRun(run.id)}>Refresh</button>
        </div>
        <p className="mt-1.5 text-sm text-slate-300"><span className="text-slate-500">Goal: </span>{run.goal}</p>
        <p className="mt-1 text-xs text-slate-500">Plan → Act → Check{run.assessor ? ` · Assessor: ${run.assessor.verdict} — ${run.assessor.note}` : ''}</p>
        <p className="mt-1 text-xs font-semibold text-slate-400">Recorded run replay</p>
        {(() => {
          const totalMs = run.duration_ms ?? run.elapsed_ms ??
            steps.reduce<number | null>((acc, st) => { const d = stepDurationMs(st); return d == null ? acc : (acc ?? 0) + d }, null)
          const liveMs = runActive && run.created_at
            ? Math.max(0, nowMs - new Date(run.created_at).getTime()) : null
          const pct = run.progress != null && isFinite(run.progress)
            ? Math.max(0, Math.min(100, run.progress <= 1 ? run.progress * 100 : run.progress))
            : run.max_steps ? Math.min(100, ((run.step_count ?? steps.length) / run.max_steps) * 100) : null
          return <>
            {run.narration && (
              <p className="mt-2 rounded-xl border border-cyan-400/25 bg-cyan-400/5 px-3.5 py-2.5 text-sm text-cyan-100">
                <span className="font-semibold">ULTRON: </span>{run.narration}
              </p>
            )}
            <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs text-slate-400">
              {isInstant(run) && <TimingBadge ms={totalMs} instant />}
              {!isInstant(run) && totalMs != null && <span>Steps took <b className="text-slate-200">{fmtDuration(totalMs)}</b> total</span>}
              {liveMs != null && isFinite(liveMs) && <span>· running for <b className="text-cyan-200">{fmtDuration(liveMs)}</b></span>}
              {pct != null && <span>· {Math.round(pct)}% of step budget</span>}
            </div>
            {pct != null && (
              <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-800" role="progressbar"
                aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}
                aria-label={`Run progress ${Math.round(pct)} percent of step budget`}>
                <div className={`h-full rounded-full transition-all ${runActive ? 'bg-gradient-to-r from-cyan-400 to-violet-500' : 'bg-gradient-to-r from-emerald-400 to-cyan-400'}`}
                  style={{ width: `${pct}%` }} />
              </div>
            )}
          </>
        })()}
        {steps.length === 0
          ? <p className="mt-3 text-sm text-slate-500">{runActive ? 'Waiting for the first step…' : 'No steps recorded for this run.'}</p>
          : <ol className="mt-3 space-y-3">
            {steps.map(s => <li key={s.id} className="rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-mono text-slate-500">#{s.idx}</span>
                <span className="font-mono font-semibold text-cyan-200">{s.action || '—'}</span>
                <RiskBadge risk={s.risk}/><StepBadge status={s.status}/>
                <TimingBadge ms={stepDurationMs(s)} instant={isInstant(s)} />
                <span className="ml-auto text-xs text-slate-600">{fmtDate(s.created_at)}</span>
              </div>
              {s.narration && <p className="mt-1.5 text-sm italic text-cyan-200/90">ULTRON: {s.narration}</p>}
              {s.thought && s.thought !== s.narration && <p className="mt-1.5 text-sm text-slate-300">{s.thought}</p>}
              {fmtParams(s.params) && <p className="mt-1 break-all font-mono text-xs text-slate-400">{fmtParams(s.params)}</p>}
              {s.risk_reason && <p className="mt-1 text-xs text-amber-200">{s.risk_reason}</p>}
              {resultText(s.result) && <p className="mt-1 break-words text-[13px] text-slate-400"><span className="text-slate-500">Result: </span>{resultText(s.result)}</p>}
              {s.screenshot_b64 && <img src={`data:image/jpeg;base64,${s.screenshot_b64}`} alt={`Screenshot at step ${s.idx} — click to enlarge`}
                className="mt-2 h-28 cursor-zoom-in rounded-lg border border-slate-700/60 object-cover"
                onClick={() => setLightbox(`data:image/jpeg;base64,${s.screenshot_b64}`)}/>}
            </li>)}
          </ol>}
        {run.summary && <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200"><b>Summary:</b> {run.summary}</div>}
        {run.error && <div className="mt-4"><ErrorBox msg={run.error}/></div>}
      </div>}

      {/* Past runs */}
      {!!pastRuns.length && <div className="mt-6 border-t border-slate-800/80 pt-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-300"><History className="h-4 w-4 text-violet-300"/>Past runs
          <button className="ml-auto text-xs font-medium text-cyan-300 hover:underline" onClick={loadRuns}>Refresh</button></div>
        <div className="mt-2 space-y-1.5">
          {pastRuns.map(r => <button key={r.id} onClick={() => loadRun(r.id)}
            className={`flex w-full flex-wrap items-center gap-2 rounded-lg px-3 py-2 text-left text-sm ${run?.id === r.id ? 'bg-cyan-400/10 text-cyan-100' : 'text-slate-300 hover:bg-slate-800/60'}`}>
            <span className="min-w-0 flex-1 truncate">{r.goal}</span>
            {r.demo && <span className="badge bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/40">DEMO</span>}
            <RunBadge status={r.status}/>
            <span className="text-xs text-slate-500">{fmtDate(r.created_at)}</span>
          </button>)}
        </div>
      </div>}
    </div>

    {/* ---- Safety ---- */}
    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><ShieldAlert className="h-5 w-5 text-amber-300"/>Safety — read this once</h2>
      <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-slate-300">
        <li><b>Emergency stop:</b> the red STOP button halts a run instantly and blocks all control until you reset it.</li>
        <li><b>Failsafe:</b> slam your real mouse into the <b>top-left corner</b> of the screen to abort mouse/keyboard automation at the OS level.</li>
        <li><b>Ask mode is the default:</b> ULTRON does nothing in a run until you approve each step. In Auto mode, risky actions still always need your approval.</li>
        <li>ULTRON only acts when you press a button or start a run — it never controls the computer on its own in the background.</li>
        <li><b>Screenshots:</b> planning images are resized to 1280px JPEG (roughly a few MB per goal in transit/storage, depending on steps and screen detail). Stored step thumbnails are 960px JPEG and auto-cleaned — only the newest 20 finished runs and screenshots up to 7 days old are kept; goal/step text history stays.</li>
        <li><b>Cloud vs local:</b> Gemini/cloud Operator sends planning screenshots to that provider. ULTRON Brain/Ollama Operator vision keeps screenshots on this PC.</li>
        {status?.mock && <li>Right now the operator is in <b>MOCK mode</b>: actions hit a test screen, not your real desktop.</li>}
      </ul>
    </div>

    {lightbox && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4" onClick={() => setLightbox(null)}>
      <img src={lightbox} alt="Enlarged step screenshot" className="max-h-full max-w-full rounded-xl border border-slate-600"/>
      <button className="btn-ghost absolute right-4 top-4" aria-label="Close enlarged screenshot"><X className="h-4 w-4"/>Close</button>
    </div>}
  </div>
}
