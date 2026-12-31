import { useCallback, useEffect, useRef, useState } from 'react'
import { CheckCircle2, Cloud, Cpu, Download, Eye, Gauge, MessageSquare, Play, Sparkles, Square, Trash2, XCircle, Zap } from 'lucide-react'
import { api, errMsg } from '../api'
import type { BrainBenchmark, BrainEnginePref, BrainModel, BrainStatus, Page, Settings } from '../types'
import { PageHead, Loading, ErrorBox } from '../components/ui'
import { BRAIN_START_INTENT_KEY, BrainErrorLog, BrainStateBadge, brainInfo } from '../components/status'

const gb = (n?: number) => n == null ? '—' : `${(n / 1e9).toFixed(2)} GB`

const asEngine = (v?: string | null): BrainEnginePref | null =>
  v === 'gpu' ? 'gpu' : v === 'cpu' ? 'cpu' : null

/** Card labels straight from catalog data when the backend sends them
 *  (badge/labels/tier/speed/quality/…), with an honest fallback inferred
 *  from the model id/name + RAM for older catalogs — e.g. the 7B model
 *  reads SMARTER · SLOWER · 16 GB RAM even if no label fields arrive. */
const modelLabels = (m: BrainModel): string[] => {
  const raw: unknown[] = [m.badge, m.badges, m.label, m.labels, m.tier,
    m.quality_label, m.quality, m.intelligence, m.speed_label, m.speed]
  const out: string[] = []
  for (const v of raw) {
    const items = Array.isArray(v) ? v : typeof v === 'string' ? v.split(/[·|,]/) : []
    for (const item of items) {
      const t = String(item).trim()
      if (t && !out.some(x => x.toLowerCase() === t.toLowerCase())) out.push(t)
    }
  }
  const is7B = /7b/i.test(`${m.id} ${m.name}`)
  if (is7B && out.length === 0) out.push('Smarter', 'Slower')
  if (is7B && m.ram_gb && !out.some(x => /ram|gb/i.test(x))) out.push(`${m.ram_gb} GB RAM`)
  return out.slice(0, 4)
}

interface BenchView { tokPerSec: number | null; model: string; engine: string; detail: string }
const benchView = (r: BrainBenchmark): BenchView => {
  const tok = r.tokens_per_second ?? r.tokens_per_sec ?? r.tok_per_sec ?? r.tok_s ?? r.tps ?? r.speed ?? null
  const ms = r.duration_ms ?? r.elapsed_ms
  const bits = [
    r.tokens != null ? `${r.tokens} tokens` : '',
    ms != null ? `${(ms / 1000).toFixed(1)}s` : '',
    r.message || '',
  ].filter(Boolean)
  return {
    tokPerSec: typeof tok === 'number' && Number.isFinite(tok) ? tok : null,
    model: r.model || r.model_id || r.running_model || 'running model',
    engine: (r.engine || r.engine_active || r.active_engine || '').toString().toUpperCase(),
    detail: bits.join(' · '),
  }
}

const STATE_TEXT: Record<string, { label: string; cls: string }> = {
  not_downloaded: { label: 'Not downloaded yet', cls: 'bg-slate-400/15 text-slate-300 ring-slate-400/40' },
  downloading: { label: 'Downloading…', cls: 'bg-cyan-400/15 text-cyan-300 ring-cyan-400/40' },
  ready: { label: 'Downloaded — press Start', cls: 'bg-amber-400/15 text-amber-300 ring-amber-400/40' },
  starting: { label: 'Starting — loading model into memory…', cls: 'bg-cyan-400/15 text-cyan-300 ring-cyan-400/40' },
  running: { label: 'Running ✓ Chat can use it · Operator too unless Gemini/cloud is selected', cls: 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40' },
  stopped: { label: 'Stopped — press Start to wake it', cls: 'bg-amber-400/15 text-amber-300 ring-amber-400/40' },
  error: { label: 'Something went wrong (see message below)', cls: 'bg-rose-400/15 text-rose-300 ring-rose-400/40' },
}

export default function BrainPage({ go }: { go: (p: Page) => void }) {
  const [status, setStatus] = useState<BrainStatus | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState('')
  const [settings, setSettings] = useState<Settings | null>(null)
  const [autostartNote, setAutostartNote] = useState('')
  const [engineNote, setEngineNote] = useState('')
  const [engineSaving, setEngineSaving] = useState(false)
  const [bench, setBench] = useState<BenchView | null>(null)
  const [benchError, setBenchError] = useState('')
  const [benchBusy, setBenchBusy] = useState(false)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => { api.settings().then(setSettings).catch(() => { /* toggle explains itself */ }) }, [])

  const toggleAutostart = async (on: boolean) => {
    if (!settings) { setAutostartNote('Settings have not loaded yet, Sir — try again in a moment.'); return }
    const next = { ...settings, brain_autostart: on }
    setSettings(next); setAutostartNote('')
    try {
      const saved = await api.saveSettings(next)
      setSettings(saved)
      setAutostartNote(saved.brain_autostart === on
        ? (on ? 'Auto-start ON, Sir: the brain will start by itself when ULTRON launches (if downloaded).'
              : 'Auto-start OFF, Sir: press Start here whenever you want the brain.')
        : 'Saved, Sir, but this backend did not confirm the auto-start setting — it may need the newer backend build.')
    } catch (e) {
      setSettings(settings)
      setAutostartNote(`Could not save auto-start, Sir: ${errMsg(e)}`)
    }
  }

  const toggleEngine = async (pref: BrainEnginePref) => {
    if (!settings) { setEngineNote('Settings have not loaded yet, Sir — try again in a moment.'); return }
    if (engineSaving) return
    const prev = settings
    setSettings({ ...settings, brain_engine: pref }); setEngineNote(''); setEngineSaving(true)
    try {
      const saved = await api.saveSettings({ ...settings, brain_engine: pref })
      setSettings(saved)
      const running = status?.state === 'running'
      setEngineNote(saved.brain_engine === pref
        ? `Saved, Sir: brain engine = ${pref.toUpperCase()}. It applies on the next brain start${running ? ' — restart the brain (Stop, then Start) to use it now' : ''}.`
        : 'Saved, Sir, but this backend did not confirm the engine setting — it may need the newer backend build.')
      load()
    } catch (e) {
      setSettings(prev)
      setEngineNote(`Could not save engine choice, Sir: ${errMsg(e)}`)
    } finally { setEngineSaving(false) }
  }

  const runBenchmark = async () => {
    if (benchBusy) return
    setBench(null); setBenchError('')
    if (status?.state !== 'running') {
      setBenchError('Brain is stopped, Sir — start it first, then Benchmark measures its real speed on this PC. No fake number.')
      return
    }
    setBenchBusy(true)
    try { setBench(benchView(await api.brainBenchmark())) }
    catch (e: any) {
      setBenchError(e?.status === 400
        ? `Benchmark needs a running brain, Sir: ${errMsg(e)} Start the brain, wait for RUNNING, then try again.`
        : `Benchmark failed, Sir: ${errMsg(e)}`)
    } finally { setBenchBusy(false) }
  }

  const load = useCallback(async () => {
    try { setStatus(await api.brainStatus()); setError('') }
    catch (e) { setError(errMsg(e)) }
  }, [])

  useEffect(() => {
    load()
    timer.current = window.setInterval(load, 1500)
    return () => window.clearInterval(timer.current)
  }, [load])

  const act = async (key: string, fn: () => Promise<BrainStatus>, done: string) => {
    setBusy(key); setNotice(''); setError('')
    try { setStatus(await fn()); setNotice(done) }
    catch (e) { setError(errMsg(e)); load() }
    finally { setBusy('') }
  }

  const downloadAndStart = (m: BrainModel) => act(`dlstart-${m.id}`, async () => {
    try {
      return await api.brainDownloadAndStart(m.id)
    } catch (e: any) {
      if (e?.status !== 404 && e?.status !== 405) throw e
      // Older backend: download now, auto-start when it lands (effect below).
      try { localStorage.setItem(BRAIN_START_INTENT_KEY, m.id) } catch { /* ignore */ }
      return api.brainDownload(m.id)
    }
  }, `Downloading ${m.name}, Sir — ULTRON will start it automatically the moment it lands. Keep ULTRON open and watch the progress bar; one-time download, offline after that.`)
  const download = (m: BrainModel) => act(`dl-${m.id}`, () => api.brainDownload(m.id),
    `Downloading ${m.name}. Keep ULTRON open — you can watch the progress bar. One-time download; after this it works offline.`)
  const cancel = () => act('cancel', () => api.brainCancelDownload(),
    'Download cancelled. The partial file is kept, so Download again will resume instead of restarting.')
  const start = (m: BrainModel) => act(`start-${m.id}`, () => api.brainStart(m.id),
    `Starting ${m.name} and wiring it to AI Chat. Operator vision uses it too unless you selected a separate Operator provider (like Gemini) in Settings. Loading can take a minute on CPU — wait for the green Running badge.`)
  const stop = () => act('stop', () => api.brainStop(), 'Brain stopped. Your downloaded model is kept; press Start anytime to wake it.')
  const use = (m: BrainModel) => act(`use-${m.id}`, () => api.brainUse(m.id),
    `${m.name} is now ULTRON's brain for AI Chat. Operator vision follows it unless a separate Operator provider is selected in Settings. ${m.running ? 'It is already running — go chat!' : 'Press Start on this card to wake it.'}`)
  const remove = (m: BrainModel) => {
    if (!window.confirm(`Delete ${m.name} from this PC (${gb(m.size_bytes)})? You can download it again later.`)) return
    act(`del-${m.id}`, async () => (await api.brainDeleteModel(m.id)).status, `${m.name} deleted.`)
  }

  // Honour a remembered download-and-start intent once the model lands.
  useEffect(() => {
    if (!status || busy) return
    let intent = ''
    try { intent = localStorage.getItem(BRAIN_START_INTENT_KEY) || '' } catch { /* ignore */ }
    if (!intent) return
    const m = status.models.find(x => x.id === intent)
    if (m?.running || status.state === 'running') {
      try { localStorage.removeItem(BRAIN_START_INTENT_KEY) } catch { /* ignore */ }
      return
    }
    if (m?.installed && status.engine.installed && ['ready', 'downloaded', 'stopped'].includes(status.state)) {
      try { localStorage.removeItem(BRAIN_START_INTENT_KEY) } catch { /* ignore */ }
      void act(`start-${m.id}`, () => api.brainStart(m.id),
        `${m.name} downloaded and auto-started, Sir. Wait for the green RUNNING badge, then chat.`)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, busy])

  const state = status ? (STATE_TEXT[status.state] || STATE_TEXT.not_downloaded) : null
  const info = brainInfo(status?.state, status?.download)
  const recommended = status?.models.find(m => m.recommended) || status?.models[0]
  const dl = status?.download
  const enginePref: BrainEnginePref =
    asEngine(settings?.brain_engine) ?? asEngine(status?.engine?.preference)
    ?? asEngine(status?.settings?.brain_engine) ?? 'cpu'
  const engineActive = asEngine(status?.engine?.active)
  const engineMessage = status?.engine?.message || status?.engine?.fallback_message || ''
  const engineMismatch = !!engineActive && engineActive !== enginePref

  return <div>
    <PageHead title="ULTRON Brain" sub="ULTRON's own built-in AI — no Ollama, no API key. Download once, then chat and autonomous control run inside ULTRON itself, offline."/>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    {!status && !error ? <Loading label="Checking brain status…"/> : status && <>
    <div className="glass p-5">
      <div className="flex flex-wrap items-center gap-3">
        <Cpu className="h-6 w-6 text-cyan-300"/>
        <span className="text-lg font-semibold text-white">Brain status</span>
        {state && <span className={`badge ring-1 ${state.cls}`}>{state.label}</span>}
        {status.running_model && <span className="text-sm text-slate-400">model: <span className="font-mono text-cyan-200">{status.running_model}</span></span>}
        <span className="ml-auto text-xs text-slate-500">
          Engine: {status.engine.installed ? `llama.cpp ${status.engine.tag || ''} installed ✓` : 'downloads automatically with your first model'} · Free disk: {gb(status.disk_free_bytes)}
        </span>
      </div>
      <ol className="mt-4 grid gap-3 text-sm text-slate-300 sm:grid-cols-3">
        <li className="rounded-xl bg-slate-950/50 p-3"><b className="text-cyan-300">1. Download</b><br/>Pick the recommended model below and press Download. One time only, a few GB.</li>
        <li className="rounded-xl bg-slate-950/50 p-3"><b className="text-cyan-300">2. Start</b><br/>Press Start. ULTRON wires the brain to AI Chat automatically; Operator uses it too unless Gemini/cloud Operator is selected in Settings.</li>
        <li className="rounded-xl bg-slate-950/50 p-3"><b className="text-cyan-300">3. Talk / command</b><br/>Chat like ChatGPT, or give the Operator a goal and watch it use your mouse and keyboard — with your approval for risky steps.</li>
      </ol>
      <div className={`mt-4 rounded-2xl border px-4 py-4 ${status.state === 'running' ? 'border-emerald-400/40 bg-emerald-400/10' : status.state === 'error' ? 'border-rose-400/40 bg-rose-400/10' : 'border-cyan-400/25 bg-slate-950/50'}`}>
        <div className="flex flex-wrap items-center gap-3">
          <span className={`text-2xl font-extrabold tracking-wide ${status.state === 'running' ? 'text-emerald-300' : status.state === 'error' ? 'text-rose-300' : 'text-white'}`}>
            {info.label}
          </span>
          <BrainStateBadge state={status.state} download={status.download} />
          {status.state === 'downloading' && status.download && (
            <span className="text-sm text-cyan-200">{status.download.percent?.toFixed(1)}% · {gb(status.download.downloaded_bytes)} of {gb(status.download.total_bytes)}</span>
          )}
        </div>
        <p className="mt-1 text-sm text-slate-400">{info.hint}
          {status.state !== 'running' && ' Until the brain is running (or a Gemini/cloud key is saved), chat replies are labelled LOCAL DEMO — not a real model.'}
        </p>
        {status.state === 'downloading' && status.download && (
          <div className="mt-3 h-3 overflow-hidden rounded-full bg-slate-800">
            <div className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-violet-500 transition-all"
              style={{ width: `${Math.min(100, status.download.percent ?? 0)}%` }}/>
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {recommended && !recommended.installed && status.state !== 'downloading' && (
            <button className="btn-primary !px-5 !py-2.5 text-base" disabled={!!busy}
              onClick={() => downloadAndStart(recommended)}>
              <Download className="h-5 w-5"/>{busy === `dlstart-${recommended.id}` ? 'Starting…' : `Download + Start ${recommended.name} (one click)`}
            </button>
          )}
          {recommended?.installed && !recommended.running && status.state !== 'downloading' && (
            <button className="btn-primary !px-5 !py-2.5 text-base"
              disabled={!!busy || status.state === 'starting' || status.state === 'loading'}
              onClick={() => start(recommended)}>
              <Play className="h-5 w-5"/>{status.state === 'starting' || status.state === 'loading' ? 'Loading model…' : `Start ${recommended.name}`}
            </button>
          )}
          <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-slate-200"
            title="When ON, ULTRON starts the downloaded brain by itself every launch">
            <input type="checkbox" className="h-4 w-4 accent-cyan-400"
              checked={!!settings?.brain_autostart} disabled={!settings}
              onChange={e => void toggleAutostart(e.target.checked)}/>
            Auto-start brain when ULTRON launches
          </label>
        </div>
        {autostartNote && <p className="mt-2 text-sm text-slate-300">{autostartNote}</p>}
        <BrainErrorLog error={status.error} logTail={status.log_tail} />
      </div>
      {notice && <p className="mt-3 text-sm text-emerald-300">{notice}</p>}
      {status.state === 'running' && <div className="mt-4 flex flex-wrap gap-2">
        <button className="btn-primary" onClick={() => go('chat')}><MessageSquare className="h-4 w-4"/>Open AI Chat</button>
        <button className="btn-ghost" onClick={() => go('computer')}><Eye className="h-4 w-4"/>Open Operator</button>
        <button className="btn-danger" disabled={busy === 'stop'} onClick={stop}><Square className="h-4 w-4"/>Stop brain</button>
      </div>}
    </div>

    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white">
        <Gauge className="h-5 w-5 text-cyan-300"/>Speed vs smartness — simple choice, Sir
      </h2>
      <div className="mt-4 grid gap-3 text-sm text-slate-300 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl bg-slate-950/50 p-3">
          <b className="flex items-center gap-1.5 text-cyan-300"><Zap className="h-4 w-4"/>3B — fast default</b>
          <p className="mt-1 text-slate-400">Quickest local replies, lighter on RAM. Best everyday choice on this PC.</p>
        </div>
        <div className="rounded-xl bg-slate-950/50 p-3">
          <b className="flex items-center gap-1.5 text-violet-300"><Sparkles className="h-4 w-4"/>7B — smarter, slower</b>
          <p className="mt-1 text-slate-400">Better answers and screen understanding, but replies take longer. Needs 16 GB RAM — your PC has it, expect patience.</p>
        </div>
        <div className="rounded-xl bg-slate-950/50 p-3">
          <b className="flex items-center gap-1.5 text-emerald-300"><Cpu className="h-4 w-4"/>GPU — faster if it works</b>
          <p className="mt-1 text-slate-400">Uses your Intel Arc graphics. If Arc/Vulkan works here, local replies speed up; if not, ULTRON falls back to CPU and says so below.</p>
        </div>
        <div className="rounded-xl bg-slate-950/50 p-3">
          <b className="flex items-center gap-1.5 text-amber-300"><Cloud className="h-4 w-4"/>Cloud — fastest</b>
          <p className="mt-1 text-slate-400">Gemini in Settings is the fastest/smartest, but needs internet + your API key, and Operator screenshots leave this PC. Local brain = private + offline.</p>
        </div>
      </div>

      <div className="mt-5 flex flex-wrap items-start gap-x-8 gap-y-4 border-t border-slate-700/60 pt-4">
        <div>
          <div className="text-sm font-semibold text-white">Brain engine</div>
          <div className="mt-2 inline-flex overflow-hidden rounded-xl ring-1 ring-slate-600" role="group" aria-label="Brain engine">
            {(['cpu', 'gpu'] as BrainEnginePref[]).map(pref => (
              <button key={pref} type="button" aria-pressed={enginePref === pref}
                disabled={!settings || engineSaving}
                onClick={() => void toggleEngine(pref)}
                className={`px-4 py-2 text-sm font-semibold transition ${enginePref === pref
                  ? 'bg-cyan-400/20 text-cyan-200' : 'bg-slate-950/50 text-slate-400 hover:text-slate-200'} disabled:opacity-50`}>
                {pref === 'cpu' ? 'CPU (safe)' : 'GPU · Intel Arc'}
              </button>
            ))}
          </div>
          <p className="mt-2 max-w-md text-xs leading-relaxed text-slate-500">
            Saved choice applies on the <b className="text-slate-300">next brain start</b> — if the brain is
            running, restart it (Stop, then Start) to switch. GPU is a try-it: if it
            cannot run here, ULTRON falls back to CPU instead of failing.
          </p>
          {engineNote && <p className="mt-2 max-w-md text-sm text-slate-300">{engineNote}</p>}
        </div>
        <div className="text-sm">
          <div className="font-semibold text-white">Engine now</div>
          <div className="mt-2 space-y-1 text-slate-300">
            <div>Your choice: <b className="text-cyan-200">{enginePref.toUpperCase()}</b></div>
            <div>Running on: {engineActive
              ? <b className={engineMismatch ? 'text-amber-300' : 'text-emerald-300'}>{engineActive.toUpperCase()}</b>
              : <span className="text-slate-500">{status.state === 'running' ? 'not reported by backend' : 'brain not running — applies at next start'}</span>}</div>
          </div>
          {engineMismatch && (
            <p className="mt-2 max-w-md rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-2 text-xs leading-relaxed text-amber-100">
              Running on {engineActive!.toUpperCase()} even though {enginePref.toUpperCase()} is selected, Sir —
              either it fell back, or the choice changed after the brain started (restart the brain to apply).
            </p>
          )}
          {engineMessage && <p className="mt-2 max-w-md text-xs leading-relaxed text-slate-400">{engineMessage}</p>}
        </div>
        <div className="text-sm">
          <div className="font-semibold text-white">Real speed test</div>
          <button className="btn-ghost mt-2" disabled={benchBusy} onClick={() => void runBenchmark()}>
            <Gauge className="h-4 w-4"/>{benchBusy ? 'Benchmarking… (brain is thinking)' : 'Benchmark brain'}
          </button>
          <p className="mt-2 max-w-xs text-xs leading-relaxed text-slate-500">
            Asks the running brain to generate text and measures tokens/sec on this PC.
            Higher = faster. Try CPU vs GPU, or 3B vs 7B, and compare honestly.
          </p>
          {bench && (
            <div className="mt-3 rounded-xl border border-emerald-400/40 bg-emerald-400/10 px-4 py-3">
              <div className="text-2xl font-extrabold text-emerald-300">
                {bench.tokPerSec != null ? `${bench.tokPerSec.toFixed(1)} tok/s` : 'Done — speed not reported'}
              </div>
              <div className="mt-0.5 text-xs text-slate-300">
                {bench.model}{bench.engine ? ` · ${bench.engine}` : ''}{bench.detail ? ` · ${bench.detail}` : ''}
              </div>
            </div>
          )}
          {benchError && <p className="mt-3 max-w-xs rounded-lg border border-rose-400/40 bg-rose-400/10 px-3 py-2 text-xs leading-relaxed text-rose-200">{benchError}</p>}
        </div>
      </div>
    </div>

    <div className="mt-5 grid gap-5 lg:grid-cols-3">
      {status.models.map(m => {
        const downloadingThis = !!dl && dl.model_id === m.id
        const pct = downloadingThis ? (dl.percent ?? 0) : 0
        return <div key={m.id} className={`glass flex flex-col p-5 ${m.recommended ? 'ring-1 ring-cyan-400/40' : /7b/i.test(`${m.id} ${m.name}`) ? 'ring-1 ring-violet-400/40' : ''}`}>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold text-white">{m.name}</h2>
            {m.recommended && <span className="badge bg-cyan-400/15 text-cyan-300 ring-1 ring-cyan-400/40">RECOMMENDED</span>}
            {m.kind === 'vision'
              ? <span className="badge bg-violet-400/15 text-violet-300 ring-1 ring-violet-400/40"><Eye className="h-3 w-3"/> Chat + Vision</span>
              : <span className="badge bg-slate-400/15 text-slate-300 ring-1 ring-slate-400/40"><MessageSquare className="h-3 w-3"/> Chat only</span>}
            {modelLabels(m).map(l => (
              <span key={l} className="badge bg-violet-400/10 text-violet-200 ring-1 ring-violet-400/30">{l}</span>
            ))}
          </div>
          <p className="mt-2 flex-1 text-sm leading-relaxed text-slate-400">{m.description || m.note || m.recommended_for || ''}</p>
          <div className="mt-3 space-y-1 text-sm text-slate-300">
            <div>Download size: <b className="text-white">{gb(m.size_bytes)}</b>{!status.engine.installed && <span className="text-slate-500"> + ~28 MB engine</span>}</div>
            <div>RAM: {m.ram_note || (m.ram_gb ? `${m.ram_gb} GB` : '—')}</div>
            <div>{m.installed
              ? <span className="inline-flex items-center gap-1 text-emerald-300"><CheckCircle2 className="h-4 w-4"/> Downloaded{m.running ? ' · Running now' : ''}</span>
              : m.partial_bytes > 0 && !downloadingThis
                ? <span className="text-amber-300">Partially downloaded ({gb(m.partial_bytes)}) — Download resumes it</span>
                : <span className="text-slate-500">Not downloaded</span>}</div>
          </div>

          {downloadingThis && <div className="mt-4">
            <div className="h-3 overflow-hidden rounded-full bg-slate-800">
              <div className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-violet-500 transition-all" style={{ width: `${Math.min(100, pct)}%` }}/>
            </div>
            <p className="mt-1.5 text-xs text-slate-400">
              {pct.toFixed(1)}% · {gb(dl.downloaded_bytes)} of {gb(dl.total_bytes)}
              {dl.phase === 'engine' ? ' · downloading engine' : dl.phase === 'extracting' ? ' · unpacking engine' : dl.file ? ` · ${dl.file}` : ''}
            </p>
          </div>}

          <div className="mt-4 flex flex-wrap gap-2">
            {(!m.installed || !status.engine.installed) && !downloadingThis && <>
              <button className="btn-primary" disabled={!!busy || !!dl} onClick={() => downloadAndStart(m)}
                title="Download this model, then start it automatically">
                <Download className="h-4 w-4"/>{busy === `dlstart-${m.id}` ? 'Starting…' : 'Download + Start'}</button>
              <button className="btn-ghost" disabled={!!busy || !!dl} onClick={() => download(m)}>
                {busy === `dl-${m.id}` ? 'Starting…' : m.installed ? 'Download engine only' : m.partial_bytes > 0 ? 'Resume download only' : 'Download only'}</button>
            </>}
            {downloadingThis &&
              <button className="btn-danger" disabled={busy === 'cancel'} onClick={cancel}>
                <XCircle className="h-4 w-4"/>Cancel download</button>}
            {m.installed && !m.running &&
              <button className="btn-primary" disabled={!!busy || !!dl || status.state === 'starting'} onClick={() => start(m)}>
                <Play className="h-4 w-4"/>{status.state === 'starting' ? 'Starting…' : 'Start'}</button>}
            {m.running &&
              <button className="btn-danger" disabled={busy === 'stop'} onClick={stop}>
                <Square className="h-4 w-4"/>Stop</button>}
            {m.installed &&
              <button className="btn-ghost" disabled={!!busy} onClick={() => use(m)}
                title="Set ULTRON Brain + this model for AI Chat. A separately selected Gemini/cloud Operator provider is preserved.">
                Use for Chat{m.kind === 'vision' ? ' (+ local Operator)' : ''}</button>}
            {(m.installed || m.partial_bytes > 0) && !m.running && !downloadingThis &&
              <button className="btn-ghost" disabled={!!busy} onClick={() => remove(m)} title="Delete this model from disk">
                <Trash2 className="h-4 w-4"/>Delete</button>}
          </div>
        </div>
      })}
    </div>

    <div className="glass mt-5 p-5 text-sm leading-relaxed text-slate-400">
      <h2 className="font-semibold text-white">Honest notes</h2>
      <ul className="mt-2 list-disc space-y-1.5 pl-5">
        <li>The brain is an <b className="text-slate-200">open Qwen model</b> running on the open-source <b className="text-slate-200">llama.cpp</b> engine, both downloaded by ULTRON itself into <span className="font-mono text-cyan-200">brain_data</span>. ULTRON Brain is the runner/manager — not a newly trained model, and not a copy of Ollama.</li>
        <li>First download needs internet and a few GB of disk. After that, chat and local Operator vision work <b className="text-slate-200">fully offline</b> on this PC. If you select Gemini/cloud as Operator provider in Settings, Operator screenshots are sent to that provider for speed; local chat still stays here.</li>
        <li>Speed and smartness depend on your PC. The 3B model is the fast default; the 7B model is smarter but slower and needs 16 GB RAM. GPU (Intel Arc) only helps if it actually runs here — check “Engine now” above and use Benchmark for a real tokens/sec number instead of guessing. Neither local model is ChatGPT-level. Operator goals work best small and clear, in Ask mode.</li>
        <li>Gemini cloud Operator, Ollama and other API-key providers still work — switch Chat and Operator separately anytime in Settings. The brain engine listens only on <span className="font-mono text-cyan-200">127.0.0.1:{status.port}</span> (this PC only).</li>
      </ul>
    </div>
    </>}
  </div>
}
