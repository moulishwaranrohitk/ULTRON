import { Check, Cloud, KeyRound, Loader2, PlugZap, X } from 'lucide-react'
import type { BrainDownload, GeminiStatus, TestProviderResult } from '../types'
import { fmtDate } from './ui'

/** Shared Brain / Gemini status presentation. All fields optional:
 *  older backends simply render "unknown / not tested yet" instead of
 *  inventing a state. Never renders a key value — only saved Yes/No. */

export type BrainTone = 'green' | 'amber' | 'cyan' | 'rose' | 'slate'
export interface BrainInfo { label: string; short: string; tone: BrainTone; hint: string }

export function brainInfo(state?: string, download?: BrainDownload | null): BrainInfo {
  const pct = download?.percent != null ? ` ${Math.min(100, Math.max(0, download.percent)).toFixed(0)}%` : ''
  switch ((state || '').toLowerCase()) {
    case 'running':
      return { label: 'Running', short: 'RUNNING', tone: 'green', hint: 'Brain is awake and answering.' }
    case 'downloading':
      return { label: `Downloading…${pct}`, short: `DOWNLOADING${pct}`, tone: 'cyan', hint: 'One-time download. Keep ULTRON open.' }
    case 'starting': case 'loading':
      return { label: 'Loading model…', short: 'LOADING', tone: 'cyan', hint: 'Loading into memory — can take a minute on CPU.' }
    case 'ready': case 'downloaded':
      return { label: 'Downloaded — not started', short: 'DOWNLOADED', tone: 'amber', hint: 'Press Start to wake the brain.' }
    case 'stopped':
      return { label: 'Stopped', short: 'STOPPED', tone: 'amber', hint: 'Press Start to wake the brain.' }
    case 'error': case 'failed':
      return { label: 'Error', short: 'ERROR', tone: 'rose', hint: 'See the reason and log below.' }
    case 'not_downloaded': case 'not-downloaded': case 'missing':
      return { label: 'Not downloaded', short: 'NOT DOWNLOADED', tone: 'slate', hint: 'Download the free built-in brain to chat offline.' }
    default:
      return { label: state ? state.replace(/_/g, ' ') : 'Unknown', short: (state || 'UNKNOWN').replace(/_/g, ' ').toUpperCase(), tone: 'slate', hint: 'Brain state not reported by the backend yet.' }
  }
}

const TONE_CLS: Record<BrainTone, string> = {
  green: 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50',
  amber: 'bg-amber-400/15 text-amber-300 ring-amber-400/50',
  cyan: 'bg-cyan-400/15 text-cyan-300 ring-cyan-400/50',
  rose: 'bg-rose-400/15 text-rose-300 ring-rose-400/50',
  slate: 'bg-slate-400/15 text-slate-300 ring-slate-400/40',
}
const TONE_DOT: Record<BrainTone, string> = {
  green: 'bg-emerald-400', amber: 'bg-amber-400', cyan: 'bg-cyan-300',
  rose: 'bg-rose-400', slate: 'bg-slate-500',
}

export function BrainStateBadge({ state, download }: { state?: string; download?: BrainDownload | null }) {
  const info = brainInfo(state, download)
  const busy = info.tone === 'cyan'
  return (
    <span className={`badge ring-1 ${TONE_CLS[info.tone]}`}>
      {busy
        ? <Loader2 className="h-3 w-3 animate-spin" />
        : <span className={`h-2 w-2 rounded-full ${TONE_DOT[info.tone]} ${info.tone === 'green' ? 'pulse-dot' : ''}`} />}
      BRAIN: {info.short}
    </span>
  )
}

export function logTailText(tail?: string | string[] | null): string {
  if (!tail) return ''
  const text = Array.isArray(tail) ? tail.join('\n') : tail
  return text.trim().split('\n').slice(-12).join('\n')
}

export function BrainErrorLog({ error, logTail }: { error?: string; logTail?: string | string[] | null }) {
  const log = logTailText(logTail)
  if (!error && !log) return null
  return (
    <div className="mt-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-3 text-sm text-rose-100">
      {error && <p className="whitespace-pre-wrap"><b>Brain error:</b> {error}</p>}
      {log && (
        <>
          <p className="mt-2 text-xs font-semibold uppercase tracking-wider text-rose-300">Last brain log lines</p>
          <pre className="mt-1 max-h-44 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-950/70 p-2.5 font-mono text-[11px] leading-relaxed text-slate-300">{log}</pre>
        </>
      )}
    </div>
  )
}

/** Download-and-start with fallback for backends without the combined
 *  route: start the download and remember the intent so the page can
 *  auto-start the model the moment it lands (see BrainPage/HUD poll). */
export const BRAIN_START_INTENT_KEY = 'ultron-brain-start-after-download'

export function PassFail({ label, value }: { label: string; value?: boolean }) {
  if (value == null) return <span className="badge bg-slate-400/15 text-slate-400 ring-1 ring-slate-400/40">{label}: not reported</span>
  return value
    ? <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/50"><Check className="h-3 w-3" />{label}: pass</span>
    : <span className="badge bg-rose-400/15 text-rose-300 ring-1 ring-rose-400/50"><X className="h-3 w-3" />{label}: FAIL</span>
}

export function GeminiCard({ gemini, keySavedFallback, operatorProvider, operatorModel,
  onTest, testing, testResult, compact }: {
  gemini?: GeminiStatus | null
  /** From /api/providers configured flag when /api/status has no gemini block yet. */
  keySavedFallback?: boolean
  operatorProvider?: string
  operatorModel?: string
  onTest?: () => void
  testing?: boolean
  testResult?: TestProviderResult | null
  compact?: boolean
}) {
  const keySaved = gemini?.key_saved ?? keySavedFallback
  const provider = gemini?.operator_provider || operatorProvider
  const model = gemini?.operator_model || operatorModel
  const last = gemini?.last_test
  // A just-run test result is fresher than the stored last_test.
  const shown = testResult
    ? { ok: testResult.ok, text_ok: testResult.text_ok, vision_ok: testResult.vision_ok,
        message: testResult.message, hint: testResult.hint, tested_at: testResult.tested_at }
    : last
  const isOperator = (provider || '').toLowerCase() === 'gemini'
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`badge ring-1 ${keySaved ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50' : keySaved === false ? 'bg-amber-400/15 text-amber-300 ring-amber-400/50' : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
          <KeyRound className="h-3 w-3" />
          Key saved: {keySaved == null ? 'unknown' : keySaved ? 'Yes ✓' : 'No'}
        </span>
        {shown && (shown.ok
          ? <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/50"><Check className="h-3 w-3" />Last test OK</span>
          : <span className="badge bg-rose-400/15 text-rose-300 ring-1 ring-rose-400/50"><X className="h-3 w-3" />Last test FAILED</span>)}
        {!shown && <span className="badge bg-slate-400/15 text-slate-300 ring-1 ring-slate-400/40">Not tested yet</span>}
      </div>
      <dl className={`${compact ? 'mt-2 space-y-0.5 text-xs' : 'mt-2.5 space-y-1 text-sm'} text-slate-400`}>
        <div className="flex flex-wrap gap-x-2">
          <dt className="text-slate-500">Operator provider:</dt>
          <dd className="text-slate-200">{provider || '—'}{isOperator ? ' (Gemini is your Operator)' : provider ? ' (Gemini is not the Operator right now)' : ''}</dd>
        </div>
        <div className="flex flex-wrap gap-x-2">
          <dt className="text-slate-500">Operator model:</dt>
          <dd className="break-all font-mono text-[12px] text-slate-200">{model || '—'}</dd>
        </div>
        {shown?.tested_at && (
          <div className="flex flex-wrap gap-x-2">
            <dt className="text-slate-500">Last tested:</dt>
            <dd className="text-slate-200">{fmtDate(shown.tested_at)}</dd>
          </div>
        )}
      </dl>
      {shown && (
        <div className="mt-2.5">
          <div className="flex flex-wrap gap-1.5">
            <PassFail label="Text" value={shown.text_ok} />
            <PassFail label="Vision" value={shown.vision_ok} />
          </div>
          {shown.message && <p className={`mt-2 whitespace-pre-wrap ${compact ? 'text-xs' : 'text-sm'} ${shown.ok ? 'text-emerald-200' : 'text-rose-200'}`}>{shown.message}</p>}
          {shown.hint && <p className={`mt-1 whitespace-pre-wrap text-amber-200 ${compact ? 'text-xs' : 'text-sm'}`}>Hint: {shown.hint}</p>}
        </div>
      )}
      {!keySaved && keySaved !== undefined && (
        <p className={`mt-2 text-amber-200 ${compact ? 'text-xs' : 'text-sm'}`}>
          No Gemini key saved yet, Sir — run <span className="font-mono">setup-gemini.bat</span> and paste the
          free AI Studio key into its hidden prompt. Never paste it here or in chat.
        </p>
      )}
      {onTest && (
        <button className="btn-ghost mt-3 !py-1.5 text-xs" disabled={testing} onClick={onTest}
          title="Ask Gemini for a text reply and a vision reply, and show each result separately">
          {testing ? <Loader2 className="h-4 w-4 animate-spin" /> : <PlugZap className="h-4 w-4" />}
          {testing ? 'Testing Gemini…' : 'Test Gemini'}
          <Cloud className="h-3.5 w-3.5 text-amber-300" />
        </button>
      )}
    </div>
  )
}
