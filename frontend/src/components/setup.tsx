import { useEffect, useState, type ReactNode } from 'react'
import { Check, ChevronDown, ChevronUp, Cloud, ListChecks, Loader2, ShieldAlert, X } from 'lucide-react'
import type { TestProviderResult } from '../types'
import { PassFail } from './status'

/** First-run setup checklist + "Gemini key saved but not selected" prompt.
 *  Every tick is driven by real backend/app state passed in by the page;
 *  nothing here invents a state. The only persisted bits are UI choices:
 *  dismissing the card once complete, and Sir confirming wake listening
 *  is on in the desktop pet (the HUD cannot see the pet's mic state). */

export const SETUP_DISMISSED_KEY = 'ultron-setup-dismissed-v1'
export const WAKE_PET_CONFIRMED_KEY = 'ultron-wake-pet-confirmed-v1'

export type SetupStepState = 'done' | 'todo' | 'blocked' | 'busy'
export interface SetupStep {
  id: string
  title: string
  detail?: ReactNode
  state: SetupStepState
  action?: ReactNode
  /** Optional steps (e.g. Opensky) never block setup completion. */
  optional?: boolean
}

function readFlag(key: string): boolean {
  try { return localStorage.getItem(key) === '1' } catch { return false }
}
function writeFlag(key: string, on: boolean) {
  try {
    if (on) localStorage.setItem(key, '1')
    else localStorage.removeItem(key)
  } catch { /* private mode: dismissal just won't persist */ }
}

export function SetupChecklist({ steps, loaded }: { steps: SetupStep[]; loaded: boolean }) {
  const coreSteps = steps.filter(s => !s.optional)
  const doneCount = coreSteps.filter(s => s.state === 'done').length
  const complete = coreSteps.length > 0 && doneCount === coreSteps.length
  // Slim bar by default so the HUD hero (core + command bar) stays composed
  // in one viewport like the concept; the full checklist is one click away
  // and the next step's action stays right on the bar.
  const [collapsed, setCollapsed] = useState(true)
  const [dismissed, setDismissed] = useState(() => readFlag(SETUP_DISMISSED_KEY))

  // A dismissed card comes back the moment any step regresses, as the slim
  // bar, until Sir dismisses it again once complete.
  useEffect(() => {
    if (loaded && !complete && dismissed) {
      writeFlag(SETUP_DISMISSED_KEY, false)
      setDismissed(false)
      setCollapsed(true)
    }
  }, [loaded, complete, dismissed])

  if (complete && dismissed) return null

  const nextStep = coreSteps.find(s => s.state !== 'done')
  const dismiss = () => { writeFlag(SETUP_DISMISSED_KEY, true); setDismissed(true) }

  if (collapsed) {
    return (
      <section aria-label="ULTRON setup checklist"
        className={`glass hud-panel mb-3 flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5 ${complete ? 'border-emerald-400/40' : 'border-amber-400/40'}`}>
        <ListChecks className={`h-5 w-5 shrink-0 ${complete ? 'text-emerald-300' : 'text-amber-300'}`} />
        <p className="min-w-0 flex-1 text-sm text-slate-200">
          {complete
            ? <><b className="text-emerald-200">Setup complete, Sir</b> — Brain, Gemini Operator and wake are all ready.</>
            : <><b className="text-amber-200">Setup {doneCount}/{coreSteps.length} done, Sir</b>
                {nextStep ? <> — next: <span className="text-slate-100">{nextStep.title}</span></> : null}</>}
        </p>
        <span className="flex shrink-0 items-center gap-1" aria-hidden="true">
          {coreSteps.map(s => (
            <span key={s.id} className={`h-1.5 w-5 rounded-full ${s.state === 'done' ? 'bg-emerald-400' : s.state === 'busy' ? 'bg-cyan-400 pulse-dot' : s.state === 'blocked' ? 'bg-slate-700' : 'bg-amber-400/70'}`} />
          ))}
        </span>
        {/* The next step stays actionable without expanding the card. */}
        {!complete && nextStep?.action}
        {complete && (
          <button className="btn-ghost !py-1.5 text-xs" onClick={dismiss}>
            <X className="h-4 w-4" />Dismiss
          </button>
        )}
        <button className="btn-ghost !py-1.5 text-xs" onClick={() => setCollapsed(false)}
          aria-expanded={false}>
          <ChevronDown className="h-4 w-4" />Show checklist
        </button>
      </section>
    )
  }

  return (
    <section aria-label="ULTRON setup checklist"
      className={`glass hud-panel mb-4 p-4 sm:p-5 ${complete ? 'border-emerald-400/40' : 'border-amber-400/50 shadow-glow'}`}>
      <div className="flex flex-wrap items-center gap-3">
        <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full ring-1 ${complete ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50' : 'bg-amber-400/15 text-amber-300 ring-amber-400/50'}`}>
          {complete ? <Check className="h-5 w-5" /> : <ListChecks className="h-5 w-5" />}
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-base font-bold text-white sm:text-lg">
            {complete ? 'All set, Sir — setup complete' : 'Finish setup, Sir'}
          </h2>
          <p className="text-xs leading-relaxed text-slate-400 sm:text-sm">
            {complete
              ? 'Brain running, Gemini on Operator, test passed, wake listening on. Dismiss this card and it stays away unless a step slips back.'
              : 'These selections make ULTRON work first try. Each tick comes from ULTRON’s real state — press the button on the step that is not ticked yet.'}
          </p>
        </div>
        <span className={`badge ring-1 ${complete ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50' : 'bg-amber-400/15 text-amber-300 ring-amber-400/50'}`}>
          {doneCount}/{coreSteps.length} DONE
        </span>
        <button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={() => setCollapsed(true)}
          aria-expanded={true} title="Collapse the checklist (it stays visible as a slim bar until setup is complete)">
          <ChevronUp className="h-4 w-4" />Collapse
        </button>
        {complete && (
          <button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={dismiss}
            title="Hide the checklist. It reappears by itself if a step regresses.">
            <X className="h-4 w-4" />Dismiss
          </button>
        )}
      </div>

      <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-800" role="progressbar"
        aria-valuenow={doneCount} aria-valuemin={0} aria-valuemax={coreSteps.length}
        aria-label={`Setup ${doneCount} of ${coreSteps.length} core steps done`}>
        <div className={`h-full rounded-full transition-all ${complete ? 'bg-gradient-to-r from-emerald-400 to-cyan-400' : 'bg-gradient-to-r from-amber-400 to-cyan-400'}`}
          style={{ width: `${coreSteps.length ? (doneCount / coreSteps.length) * 100 : 0}%` }} />
      </div>

      <ol className="mt-4 space-y-2.5">
        {steps.map((step, i) => (
          <li key={step.id}
            className={`flex flex-col gap-2.5 rounded-xl border px-3.5 py-3 sm:flex-row sm:items-center ${step.state === 'done'
              ? 'border-emerald-400/25 bg-emerald-400/5'
              : step.state === 'blocked'
                ? 'border-slate-700/70 bg-slate-950/40'
                : 'border-cyan-400/30 bg-cyan-400/5'}`}>
            <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ring-1 ${step.state === 'done'
              ? 'bg-emerald-400/20 text-emerald-200 ring-emerald-400/60'
              : step.state === 'busy'
                ? 'bg-cyan-400/15 text-cyan-200 ring-cyan-400/50'
                : step.state === 'blocked'
                  ? 'bg-slate-800 text-slate-400 ring-slate-600/60'
                  : 'bg-amber-400/15 text-amber-200 ring-amber-400/50'}`}
              aria-hidden="true">
              {step.state === 'done' ? <Check className="h-5 w-5" />
                : step.state === 'busy' ? <Loader2 className="h-4 w-4 animate-spin" />
                : i + 1}
            </span>
            <div className="min-w-0 flex-1">
              <div className={`flex flex-wrap items-center gap-2 text-sm font-semibold ${step.state === 'done' ? 'text-emerald-100' : 'text-white'}`}>
                {step.title}
                {step.optional && (
                  <span className="badge bg-violet-400/15 text-violet-300 ring-1 ring-violet-400/40">
                    OPTIONAL · SKIPPABLE
                  </span>
                )}
                {step.state === 'done' && <span className="sr-only"> (done)</span>}
              </div>
              {step.detail && (
                <div className="mt-0.5 text-xs leading-relaxed text-slate-400">{step.detail}</div>
              )}
            </div>
            {step.action && <div className="flex shrink-0 flex-wrap gap-2">{step.action}</div>}
          </li>
        ))}
      </ol>
    </section>
  )
}

/** Prompt shown when a Gemini key is saved but the Operator is not using
 *  Gemini yet — the exact selection that is easy to miss. One click saves
 *  operator_provider=gemini (vision model back to the Gemini default) and
 *  immediately runs the provider test; the result stays visible here even
 *  though the prompt itself no longer applies once switched. */
export function GeminiSwitchBanner({ prompt, busy, result, error, onApplyTest, onDismissResult }: {
  prompt: boolean
  busy?: boolean
  result?: TestProviderResult | null
  error?: string
  onApplyTest: () => void
  onDismissResult?: () => void
}) {
  if (!prompt && !result && !error) return null
  return (
    <section aria-label="Switch Operator to Gemini"
      className={`glass hud-panel mb-3 p-3.5 sm:px-4 ${result && !error
        ? result.ok ? 'border-emerald-400/40' : 'border-rose-400/40'
        : 'border-amber-400/50 shadow-glow'}`}>
      {result ? (
        <div className="flex flex-wrap items-start gap-3">
          <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full ring-1 ${result.ok ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50' : 'bg-rose-400/15 text-rose-300 ring-rose-400/50'}`}>
            {result.ok ? <Check className="h-5 w-5" /> : <X className="h-5 w-5" />}
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-bold text-white">
              {result.ok
                ? 'Operator switched to Gemini, Sir — test passed'
                : 'Operator switched to Gemini, Sir — but the test failed'}
            </h2>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <PassFail label="Text" value={result.text_ok} />
              <PassFail label="Vision" value={result.vision_ok} />
              {(result.provider || result.model) && (
                <span className="badge bg-slate-400/15 font-mono text-slate-300 ring-1 ring-slate-400/40">
                  {result.provider}{result.model ? ` / ${result.model}` : ''}
                </span>
              )}
            </div>
            {result.message && (
              <p className={`mt-2 whitespace-pre-wrap text-sm ${result.ok ? 'text-emerald-200' : 'text-rose-200'}`}>{result.message}</p>
            )}
            {result.hint && <p className="mt-1 whitespace-pre-wrap text-sm text-amber-200">Hint: {result.hint}</p>}
            <p className="mt-2 flex gap-1.5 text-xs leading-relaxed text-slate-400">
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
              <span>Privacy, Sir: with Gemini as Operator, screenshots of your screen are sent to Google for planning. Chat can stay on the local ULTRON Brain.</span>
            </p>
          </div>
          {onDismissResult && (
            <button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={onDismissResult}>
              <X className="h-4 w-4" />Dismiss
            </button>
          )}
        </div>
      ) : (
        <div className="flex flex-wrap items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/50">
            <Cloud className="h-5 w-5" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-[15px] font-bold text-white">
              Gemini key saved, Sir — switch Operator to Gemini for fast screen control?
            </h2>
            <p className="mt-0.5 text-[13px] leading-relaxed text-slate-300">
              Your key is saved, but the Operator is not using Gemini yet, so screen
              control is still on the slower local path. One click selects Gemini
              (default vision model) and tests text + vision straight away.
            </p>
            <p className="mt-1 flex gap-1.5 text-xs leading-relaxed text-amber-200">
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>Privacy, Sir: with Gemini as Operator, screenshots of your screen are sent to Google for planning. It needs internet. Chat can stay private on the local ULTRON Brain.</span>
            </p>
            {error && <p className="mt-2 whitespace-pre-wrap text-sm text-rose-200">{error}</p>}
          </div>
          <button className="btn-primary shrink-0 !py-2.5" disabled={busy} onClick={onApplyTest}
            title="Save Operator provider = Google Gemini (vision model: Gemini default), then run the Gemini text + vision test">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Cloud className="h-4 w-4" />}
            {busy ? 'Switching + testing…' : 'Switch Operator to Gemini + test'}
          </button>
        </div>
      )}
    </section>
  )
}
