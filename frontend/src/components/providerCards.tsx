import { Bot, Check, Cloud, Cpu, KeyRound, Loader2, PlugZap, Route, ShieldAlert, Sparkles, X } from 'lucide-react'
import type { Provider, ProviderLastTest, ProviderStatusEntry, ProvidersStatus, TestProviderResult } from '../types'
import { PassFail } from './status'
import { fmtDate } from './ui'

/** Provider status cards for Settings: ULTRON Brain, Gemini, OpenAI,
 *  Claude, OpenRouter. Data comes from /api/status.providers_status when
 *  the backend provides it, falling back to /api/providers configured
 *  flags and the current settings selection. Only known-safe fields are
 *  read from each entry — a key value is never rendered, only Yes/No. */

interface ProviderMeta {
  id: string
  label: string
  short: string
  icon: typeof Cpu
  iconCls: string
  cloud: boolean
  cost: string
  costCls: string
  guidance: string
  setupHint: string
  failHint: string
}

const META: ProviderMeta[] = [
  {
    id: 'ultron-brain', label: 'ULTRON Brain', short: 'Brain', icon: Cpu,
    iconCls: 'text-cyan-300', cloud: false,
    cost: 'Free · local · offline', costCls: 'text-emerald-300',
    guidance: 'Built-in local brain, Sir — no API key, no account. Download + Start it on the ULTRON Brain page. Chat and screenshots stay on this PC.',
    setupHint: 'Open the ULTRON Brain page, Download + Start the brain, then test again, Sir.',
    failHint: 'Check the Brain page, Sir: the brain must be downloaded and running (Start) before it can answer.',
  },
  {
    id: 'gemini', label: 'Google Gemini', short: 'Gemini', icon: Cloud,
    iconCls: 'text-amber-300', cloud: true,
    cost: 'Free tier · no cost within free limits', costCls: 'text-emerald-300',
    guidance: 'Run setup-gemini.bat and paste a free Google AI Studio API key into its hidden prompt. Gemini Premium is a subscription, not an API key — the free AI Studio key is separate.',
    setupHint: 'Run setup-gemini.bat, paste the free AI Studio key into its hidden prompt, restart ULTRON, then test again, Sir.',
    failHint: 'Check the AI Studio key with setup-gemini.bat, restart the backend, and check internet + free-tier limits, Sir.',
  },
  {
    id: 'openai', label: 'OpenAI / ChatGPT', short: 'OpenAI', icon: Sparkles,
    iconCls: 'text-emerald-300', cloud: true,
    cost: 'Paid API · billing separate, costs money', costCls: 'text-amber-300',
    guidance: 'Run setup-openai.bat and paste an OpenAI API key into its hidden prompt. ChatGPT Plus is a subscription, not API access — API billing is separate and usage costs money.',
    setupHint: 'Run setup-openai.bat, paste the OpenAI API key into its hidden prompt, restart ULTRON, then test again, Sir.',
    failHint: 'Check the API key with setup-openai.bat, API billing/credits on the OpenAI platform, internet, and the model name, Sir.',
  },
  {
    id: 'anthropic', label: 'Claude (Anthropic)', short: 'Claude', icon: Bot,
    iconCls: 'text-orange-300', cloud: true,
    cost: 'Paid API · billing separate, costs money', costCls: 'text-amber-300',
    guidance: 'Run setup-claude.bat and paste an Anthropic API key into its hidden prompt. Claude Pro is a subscription, not API access — API billing is separate and usage costs money.',
    setupHint: 'Run setup-claude.bat, paste the Anthropic API key into its hidden prompt, restart ULTRON, then test again, Sir.',
    failHint: 'Check the API key with setup-claude.bat, API billing/credits in the Anthropic Console, internet, and the model name, Sir.',
  },
  {
    id: 'openrouter', label: 'OpenRouter', short: 'OpenRouter', icon: Route,
    iconCls: 'text-violet-300', cloud: true,
    cost: 'Pay-per-use credits · cost depends on model', costCls: 'text-amber-300',
    guidance: 'Run setup-openrouter.bat and paste an OpenRouter API key into its hidden prompt. One key reaches many models; credits/billing are separate and most models cost money per use.',
    setupHint: 'Run setup-openrouter.bat, paste the OpenRouter API key into its hidden prompt, restart ULTRON, then test again, Sir.',
    failHint: 'Check the API key with setup-openrouter.bat, OpenRouter credits, internet, and that the model ID exists, Sir.',
  },
]

export const providerFailHint = (id: string) =>
  META.find(m => m.id === id)?.failHint ||
  'Check the API key, billing/credits, internet and model name, Sir.'

function normalizeEntries(status?: ProvidersStatus | null): Record<string, ProviderStatusEntry> {
  const out: Record<string, ProviderStatusEntry> = {}
  if (!status) return out
  if (Array.isArray(status)) {
    for (const e of status) {
      const id = e?.id || e?.provider
      if (id) out[id] = e
    }
  } else {
    for (const [id, e] of Object.entries(status)) {
      if (e && typeof e === 'object') out[id] = e
    }
  }
  return out
}

export function ProviderStatusCards({ providersStatus, providers, chatProvider, operatorProvider,
  chatModel, visionModel, brainState, brainRunningModel, geminiLastTest,
  results, testingId, disabled, onTest }: {
  providersStatus?: ProvidersStatus | null
  providers: Provider[]
  chatProvider: string
  operatorProvider: string
  chatModel?: string
  visionModel?: string
  brainState?: string
  brainRunningModel?: string | null
  geminiLastTest?: ProviderLastTest | null
  results: Record<string, TestProviderResult>
  testingId: string
  disabled?: boolean
  onTest: (id: string) => void
}) {
  const entries = normalizeEntries(providersStatus)
  // Any provider the backend returns that has no hand-written card above
  // (e.g. NVIDIA, if/when the backend lists it) still gets a real card
  // automatically from its backend data — nothing hard-coded per provider.
  const known = new Set(META.map(m => m.id))
  const extraIds = [...new Set([
    ...providers.map(pr => pr.id),
    ...Object.keys(entries),
  ])].filter(id => id && !known.has(id))
  const allMeta: ProviderMeta[] = [...META, ...extraIds.map(id => {
    const listed = providers.find(pr => pr.id === id)
    const entry = entries[id]
    const label = listed?.name || entry?.name || id
    return {
      id, label, short: label, icon: PlugZap, iconCls: 'text-violet-300',
      cloud: entry?.cloud ?? listed?.cloud ?? true,
      cost: 'Cost depends on this provider — check its pricing, Sir',
      costCls: 'text-amber-300',
      guidance: `${label} is returned by your backend, Sir. If it needs a key, it belongs only in the setup helper's hidden prompt / backend .env — never in this page or chat. Chat text and Operator screenshots go to it only if you select it above.`,
      setupHint: `Check the ${label} setup/key on the backend, restart ULTRON, then test again, Sir.`,
      failHint: `Check the ${label} key, credits/limits, internet and model name, Sir.`,
    }
  })]
  return (
    <div>
      <p className="flex gap-2 rounded-xl border border-amber-400/40 bg-amber-400/10 px-4 py-3 text-sm leading-relaxed text-amber-100">
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" />
        <span>
          <b>Honest note, Sir:</b> ChatGPT Plus, Claude Pro and Gemini Premium are
          subscriptions — they are <b>not</b> API access. API keys and API billing are
          separate, and OpenAI / Claude / OpenRouter usage <b>costs money</b> per call
          (the Test buttons make real calls too). Your chat text goes to the selected
          Chat provider and Operator screenshots go to the selected Operator provider.
          The local ULTRON Brain stays on this PC, and Gemini’s free tier costs nothing
          within its free limits. Keys are never shown here — only saved Yes/No — and
          belong only in the setup helper’s hidden prompt, never in this page or chat.
        </span>
      </p>

      <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {allMeta.map(meta => {
          const entry = entries[meta.id]
          const listed = providers.find(p => p.id === meta.id)
          const isBrain = meta.id === 'ultron-brain'
          const cloud = entry?.cloud ?? listed?.cloud ?? meta.cloud
          // Key saved Yes/No (never the key). Brain needs no key: its
          // "configured" flag means downloaded.
          const keySaved = entry?.key_saved ?? entry?.has_key ?? entry?.configured ?? listed?.configured
          const downloaded = entry?.downloaded ?? keySaved
          const isChat = entry?.selected_chat ?? entry?.is_chat ?? entry?.chat_selected ??
            (chatProvider === meta.id)
          const isOperator = entry?.selected_operator ?? entry?.is_operator ?? entry?.operator_selected ??
            (operatorProvider === meta.id)
          const shown: ProviderLastTest | TestProviderResult | null =
            results[meta.id] ?? entry?.last_test ??
            (meta.id === 'gemini' ? geminiLastTest ?? null : null)
          const testing = testingId === meta.id
          const model = entry?.model || (isChat ? chatModel : undefined) || listed?.default_model
          const vision = entry?.vision_model || entry?.operator_model ||
            (isOperator ? visionModel : undefined) || listed?.default_vision_model
          const hint = shown?.hint ||
            (shown && !shown.ok ? (keySaved === false && !isBrain ? meta.setupHint : meta.failHint)
              : keySaved === false && !isBrain ? meta.setupHint
              : isBrain && downloaded === false ? meta.setupHint
              : entry?.hint)
          return (
            <article key={meta.id} aria-label={`${meta.label} status`}
              className={`rounded-2xl border bg-slate-950/50 p-4 ${isChat || isOperator
                ? 'border-cyan-400/40 shadow-glow' : 'border-slate-700/70'}`}>
              <div className="flex flex-wrap items-center gap-2">
                <meta.icon className={`h-5 w-5 shrink-0 ${meta.iconCls}`} />
                <h3 className="font-semibold text-white">{meta.label}</h3>
                <span className={`badge ring-1 ${cloud
                  ? 'bg-amber-400/15 text-amber-300 ring-amber-400/40'
                  : 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40'}`}>
                  {cloud ? 'cloud' : 'local'}
                </span>
                {isChat && <span className="badge bg-violet-400/15 text-violet-300 ring-1 ring-violet-400/50">Chat</span>}
                {isOperator && <span className="badge bg-cyan-400/15 text-cyan-300 ring-1 ring-cyan-400/50">Operator</span>}
              </div>

              <div className="mt-3 flex flex-wrap gap-1.5">
                {isBrain ? (
                  <>
                    <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/40">
                      <KeyRound className="h-3 w-3" />Key: not needed
                    </span>
                    <span className={`badge ring-1 ${downloaded
                      ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40'
                      : downloaded === false
                        ? 'bg-amber-400/15 text-amber-300 ring-amber-400/40'
                        : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
                      Downloaded: {downloaded == null ? 'unknown' : downloaded ? 'Yes ✓' : 'No'}
                    </span>
                    {(entry?.state || brainState) && (
                      <span className={`badge ring-1 ${(entry?.state || brainState) === 'running' || entry?.running
                        ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40'
                        : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
                        Brain: {(entry?.state || brainState || '').replace(/_/g, ' ')}
                        {brainRunningModel ? ` · ${brainRunningModel}` : ''}
                      </span>
                    )}
                  </>
                ) : (
                  <span className={`badge ring-1 ${keySaved
                    ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40'
                    : keySaved === false
                      ? 'bg-amber-400/15 text-amber-300 ring-amber-400/40'
                      : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
                    <KeyRound className="h-3 w-3" />
                    Key saved: {keySaved == null ? 'unknown' : keySaved ? 'Yes ✓' : 'No'}
                  </span>
                )}
                {shown
                  ? shown.ok
                    ? <span className="badge bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-400/40"><Check className="h-3 w-3" />Last test OK</span>
                    : <span className="badge bg-rose-400/15 text-rose-300 ring-1 ring-rose-400/40"><X className="h-3 w-3" />Last test FAILED</span>
                  : <span className="badge bg-slate-400/15 text-slate-300 ring-1 ring-slate-400/40">Not tested yet</span>}
              </div>

              <p className={`mt-2.5 text-xs font-semibold ${meta.costCls}`}>{meta.cost}</p>
              {(model || vision) && (
                <dl className="mt-1.5 space-y-0.5 text-xs text-slate-400">
                  {model && <div className="flex flex-wrap gap-x-2">
                    <dt className="text-slate-500">{isChat ? 'Chat model:' : 'Default model:'}</dt>
                    <dd className="break-all font-mono text-[11px] text-slate-200">{model}</dd></div>}
                  {vision && <div className="flex flex-wrap gap-x-2">
                    <dt className="text-slate-500">{isOperator ? 'Operator vision:' : 'Vision default:'}</dt>
                    <dd className="break-all font-mono text-[11px] text-slate-200">{vision}</dd></div>}
                </dl>
              )}

              {shown && (
                <div className="mt-2.5">
                  <div className="flex flex-wrap gap-1.5">
                    <PassFail label="Text" value={shown.text_ok} />
                    <PassFail label="Vision" value={shown.vision_ok} />
                  </div>
                  {shown.message && (
                    <p className={`mt-2 whitespace-pre-wrap text-xs leading-relaxed ${shown.ok ? 'text-emerald-200' : 'text-rose-200'}`}>
                      {shown.message}
                    </p>
                  )}
                  {shown.tested_at && (
                    <p className="mt-1 text-[11px] text-slate-500">Last tested {fmtDate(shown.tested_at)}</p>
                  )}
                </div>
              )}
              {hint && <p className="mt-2 text-xs leading-relaxed text-amber-200">Hint: {hint}</p>}

              <p className="mt-2.5 text-xs leading-relaxed text-slate-400">{meta.guidance}</p>

              <button className="btn-ghost mt-3 !py-1.5 text-xs" disabled={disabled || testing}
                onClick={() => onTest(meta.id)}
                title={meta.id === 'openai' || meta.id === 'anthropic' || meta.id === 'openrouter'
                  ? `Real ${meta.label} text + vision API calls — may cost a small amount, Sir`
                  : `Ask ${meta.label} for a text reply and a vision reply, shown separately`}>
                {testing ? <Loader2 className="h-4 w-4 animate-spin" /> : <PlugZap className="h-4 w-4" />}
                {testing ? `Testing ${meta.short}…` : `Test ${meta.short}`}
              </button>
            </article>
          )
        })}
      </div>
    </div>
  )
}
