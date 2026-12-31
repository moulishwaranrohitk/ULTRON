import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Check, Download, ExternalLink, Keyboard, Loader2, Mic, Play, RefreshCw,
  Rocket, ShieldAlert, Square, X,
} from 'lucide-react'
import { api, errMsg } from '../api'
import type { EngineId, OpenskyRelease, OpenskyStatus } from '../types'

/** Opensky Bridge / Skydive Mode card (v0.6.0), shared by the HUD,
 *  the Operator page and Settings. Every status shown comes from
 *  GET /api/opensky/status — nothing is faked. Download and Install
 *  each need Sir's explicit confirmation in a dialog first; the
 *  backend re-checks `confirm: true` on its side too. */

export const OPENSKY_REPO_URL = 'https://github.com/saadkamal/opensky'

export function fmtMB(n?: number | null): string {
  if (n == null || !isFinite(n) || n < 0) return '—'
  if (n >= 1e9) return `${(n / 1e9).toFixed(2)} GB`
  return `${(n / 1e6).toFixed(n >= 1e8 ? 0 : 1)} MB`
}

function shortSha(sha?: string | null): string {
  if (!sha) return 'not reported by backend'
  return sha.length > 16 ? `${sha.slice(0, 8)}…${sha.slice(-8)}` : sha
}

type ConfirmKind = 'download' | 'install' | null

export default function OpenskyCard({ variant = 'full', onStatus, refreshSignal = 0 }: {
  variant?: 'compact' | 'full' | 'settings'
  onStatus?: (s: OpenskyStatus | null) => void
  /** Bump to force a status reload (e.g. after a HUD quick-chip switch). */
  refreshSignal?: number
}) {
  const compact = variant === 'compact'
  const [status, setStatus] = useState<OpenskyStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [release, setRelease] = useState<OpenskyRelease | null>(null)
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState<{ kind: 'ok' | 'warn' | 'err'; text: string } | null>(null)
  const [confirm, setConfirm] = useState<ConfirmKind>(null)
  const onStatusRef = useRef(onStatus)
  useEffect(() => { onStatusRef.current = onStatus }, [onStatus])

  const applyStatus = useCallback((s: OpenskyStatus | null) => {
    setStatus(s)
    if (s?.release) setRelease(s.release)
    onStatusRef.current?.(s)
  }, [])

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true)
    try {
      const s = await api.openskyStatus()
      applyStatus(s)
      setLoadError('')
    } catch (e) {
      // Backend offline / route not built yet: say so honestly,
      // never invent an installed/running state.
      setLoadError(errMsg(e))
      if (!quiet) applyStatus(null)
    } finally { setLoading(false) }
  }, [applyStatus])

  useEffect(() => { void load() }, [load])
  useEffect(() => { if (refreshSignal > 0) void load(true) }, [refreshSignal, load])

  const dl = status?.download
  const downloading = dl?.state === 'downloading' || dl?.state === 'verifying'
  // Poll real progress while a download/verify is running.
  useEffect(() => {
    if (!downloading) return
    const id = setInterval(() => { void load(true) }, 1500)
    return () => clearInterval(id)
  }, [downloading, load])

  const installed = !!status?.installed
  const running = !!status?.running
  const activeEngine: EngineId | string | undefined = status?.active_engine
  const skydiveActive = activeEngine === 'opensky'
  const shownRelease = release || status?.release || null
  const dlPct = dl && dl.total_bytes && dl.total_bytes > 0 && dl.progress_bytes != null
    ? Math.min(100, Math.max(0, (dl.progress_bytes / dl.total_bytes) * 100)) : null
  const repoUrl = status?.repo_url || OPENSKY_REPO_URL

  const statusLabel = !status
    ? (loading ? 'Checking…' : 'Unknown — backend offline')
    : running
      ? `Running${status.version ? ` · v${status.version.replace(/^v/i, '')}` : ''}`
      : installed
        ? `Installed${status.version ? ` v${status.version.replace(/^v/i, '')}` : ''}`
        : 'Not installed'

  const run = async (name: string, fn: () => Promise<{ reply?: string; message?: string } | unknown>,
    okText: string) => {
    if (busy) return
    setBusy(name); setNotice(null)
    try {
      const r = (await fn()) as { reply?: string; message?: string } | undefined
      setNotice({ kind: 'ok', text: r?.reply || r?.message || okText })
      await load(true)
    } catch (e) {
      setNotice({ kind: 'err', text: errMsg(e) })
      await load(true)
    } finally { setBusy('') }
  }

  const checkRelease = async () => {
    if (busy) return
    setBusy('check'); setNotice(null)
    try {
      const r = await api.openskyCheckRelease()
      // Contract: { release }. Tolerate a bare release object too.
      const rel = (r as { release?: OpenskyRelease | null })?.release ??
        ((r as unknown as OpenskyRelease)?.version ? (r as unknown as OpenskyRelease) : null)
      if (rel) {
        setRelease(rel)
        setNotice({ kind: 'ok', text: `Latest Opensky is v${String(rel.version).replace(/^v/i, '')}, Sir — ${fmtMB(rel.size)}. Nothing downloaded yet.` })
      } else {
        setNotice({ kind: 'warn', text: 'The backend did not return a release, Sir. Try Check latest again in a moment.' })
      }
      await load(true)
    } catch (e) {
      setNotice({ kind: 'err', text: `Could not check the latest Opensky release, Sir: ${errMsg(e)}` })
    } finally { setBusy('') }
  }

  const doDownload = () => {
    setConfirm(null)
    void run('download', () => api.openskyDownload(),
      'Download started, Sir — watch the progress bar here. You can Cancel any time.')
  }
  const doInstall = () => {
    setConfirm(null)
    void run('install', () => api.openskyInstall(),
      'Installer started, Sir. Follow the Opensky setup window, then press Refresh here.')
  }
  const doSwitch = (engine: EngineId) =>
    run(`switch-${engine}`, () => api.openskySwitch(engine),
      engine === 'opensky'
        ? 'Skydive Mode is active, Sir. Press Ctrl+Space and talk to Opensky.'
        : 'Back to ULTRON, Sir. I am your main assistant again.')

  const btnCls = compact ? '!px-2.5 !py-1.5 text-[11px]' : '!py-2 text-xs'

  return (
    <section aria-label="Opensky Skydive Mode"
      className={`glass hud-panel ${compact ? 'p-3.5' : 'p-5'} ${skydiveActive ? 'border-violet-400/50 shadow-glow' : ''}`}>
      <div className="flex flex-wrap items-center gap-2">
        <Rocket className="h-4 w-4 text-violet-300" />
        <span className="text-xs font-bold uppercase tracking-[0.18em] text-slate-300">
          Skydive Mode · Opensky
        </span>
        <span className={`ml-auto badge ring-1 ${running
          ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50'
          : installed
            ? 'bg-cyan-400/15 text-cyan-300 ring-cyan-400/50'
            : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
          {statusLabel}
        </span>
      </div>

      {/* Active engine indicator — real backend state only */}
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5" role="group" aria-label="Active engine">
        <span className={`badge ring-1 ${activeEngine === 'ultron'
          ? 'bg-cyan-400/20 text-cyan-100 ring-cyan-400/60'
          : 'bg-slate-500/10 text-slate-400 ring-slate-600/50'}`}>
          {activeEngine === 'ultron' && <Check className="h-3 w-3" />}ULTRON
          {activeEngine === 'ultron' ? ' · active' : ''}
        </span>
        <span className={`badge ring-1 ${skydiveActive
          ? 'bg-violet-400/20 text-violet-100 ring-violet-400/60'
          : 'bg-slate-500/10 text-slate-400 ring-slate-600/50'}`}>
          {skydiveActive && <Check className="h-3 w-3" />}Skydive Mode
          {skydiveActive ? ' · active' : ''}
        </span>
        {!status && !loading && (
          <span className="text-[11px] text-amber-300">engine unknown until backend replies</span>
        )}
        <button className="ml-auto text-[11px] font-medium text-cyan-300 hover:underline"
          disabled={busy !== ''} onClick={() => void load()}
          title="Re-check Opensky status from the backend">
          <RefreshCw className={`mr-1 inline h-3 w-3 ${loading ? 'animate-spin' : ''}`} />Refresh
        </button>
      </div>

      {loading && !status && (
        <p className="mt-3 flex items-center gap-2 text-sm text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-cyan-300" />Checking Opensky on this PC, Sir…
        </p>
      )}
      {!status && !loading && (
        <p className="mt-3 rounded-xl border border-amber-400/40 bg-amber-400/10 px-3 py-2.5 text-xs leading-relaxed text-amber-100">
          <b>Backend offline, Sir</b> — ULTRON cannot check Opensky right now
          {loadError ? <> ({loadError})</> : null}. Start ULTRON, then press Refresh.
          Nothing is downloaded or installed from here until the backend answers.
        </p>
      )}

      {status && (
        <>
          <p className={`mt-2.5 leading-relaxed text-slate-300 ${compact ? 'text-xs' : 'text-sm'}`}>
            {skydiveActive
              ? <>Skydive Mode is ON, Sir. Press <b className="text-violet-200">Ctrl+Space</b>, talk,
                  and Opensky sees your screen live. ULTRON is still here for Tamil, Tanglish, memory and the pet.</>
              : installed
                ? <>Opensky is ready, Sir. Switch to Skydive Mode for the fast live voice bar
                    (<b className="text-violet-200">Ctrl+Space</b>), or stay with ULTRON.</>
                : <>Opensky gives a Skydive-style live voice bar: press <b className="text-violet-200">Ctrl+Space</b>,
                    talk, and it works on your screen live. ULTRON stays your main assistant, Sir —
                    this is an extra engine, only if you want it.</>}
          </p>
          {status.exe_path && !compact && (
            <p className="mt-1 break-all font-mono text-[11px] text-slate-500">{status.exe_path}</p>
          )}

          {/* Latest release info (real, from backend) */}
          {shownRelease && (
            <div className="mt-3 rounded-xl border border-slate-700/70 bg-slate-950/50 px-3 py-2.5 text-xs leading-relaxed text-slate-300">
              <span className="font-semibold text-white">
                Latest: v{String(shownRelease.version).replace(/^v/i, '')}
              </span>
              {' · '}{fmtMB(shownRelease.size)}
              {shownRelease.asset_name ? <> · <span className="break-all font-mono text-[11px]">{shownRelease.asset_name}</span></> : null}
              <span className="mt-0.5 block text-slate-400">
                SHA-256: <span className="break-all font-mono text-[11px] text-cyan-200">{shortSha(shownRelease.sha256)}</span>
                {shownRelease.published_at
                  ? <> · released {new Date(shownRelease.published_at).toLocaleDateString()}</> : null}
              </span>
            </div>
          )}

          {/* Download progress / state */}
          {dl && dl.state !== 'idle' && (
            <div className="mt-3">
              {(dl.state === 'downloading' || dl.state === 'verifying') && (
                <>
                  <div className="h-2.5 overflow-hidden rounded-full bg-slate-800" role="progressbar"
                    aria-valuenow={dlPct != null ? Math.round(dlPct) : undefined}
                    aria-valuemin={0} aria-valuemax={100}
                    aria-label={`Opensky download ${dlPct != null ? `${Math.round(dlPct)} percent` : 'in progress'}`}>
                    <div className="h-full rounded-full bg-gradient-to-r from-violet-400 to-cyan-400 transition-all"
                      style={{ width: `${dlPct ?? 8}%` }} />
                  </div>
                  <p className="mt-1 text-xs text-violet-200">
                    {dl.state === 'verifying'
                      ? 'Verifying the download checksum, Sir…'
                      : <>Downloading{dl.version ? ` v${String(dl.version).replace(/^v/i, '')}` : ''}…{' '}
                          {fmtMB(dl.progress_bytes)} / {fmtMB(dl.total_bytes)}
                          {dlPct != null ? ` · ${dlPct.toFixed(0)}%` : ''}</>}
                  </p>
                </>
              )}
              {dl.state === 'ready' && (
                <p className="rounded-xl border border-emerald-400/40 bg-emerald-400/10 px-3 py-2.5 text-xs leading-relaxed text-emerald-100">
                  Download ready, Sir{dl.version ? ` (v${String(dl.version).replace(/^v/i, '')})` : ''}.
                  {dl.verified === true
                    ? ' Checksum verified ✓ — the file matches the official release.'
                    : dl.verified === false
                      ? ' ⚠️ Checksum NOT verified — do not install; download again.'
                      : ' Checksum result was not reported by the backend.'}
                  {' '}Press Install when you are ready — nothing installs by itself.
                </p>
              )}
              {dl.state === 'error' && (
                <p className="rounded-xl border border-rose-400/40 bg-rose-400/10 px-3 py-2.5 text-xs leading-relaxed text-rose-100">
                  Download failed, Sir{dl.error ? `: ${dl.error}` : '.'} Check internet and try Download again.
                </p>
              )}
              {dl.state === 'cancelled' && (
                <p className="text-xs text-slate-400">Download cancelled, Sir. Nothing was installed.</p>
              )}
            </div>
          )}

          {/* Actions */}
          <div className="mt-3 flex flex-wrap gap-1.5">
            <button className={`btn-ghost ${btnCls}`} disabled={busy !== '' || downloading}
              onClick={() => void checkRelease()}
              title="Ask GitHub for the latest official Opensky release (downloads nothing)">
              {busy === 'check' ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              {busy === 'check' ? 'Checking…' : 'Check latest'}
            </button>

            {!installed && !downloading && dl?.state !== 'ready' && (
              <button className={`btn-primary ${btnCls}`} disabled={busy !== '' || !shownRelease}
                title={shownRelease
                  ? `Download Opensky v${String(shownRelease.version).replace(/^v/i, '')} (${fmtMB(shownRelease.size)}) — you confirm first`
                  : 'Press Check latest first, Sir, so you see the version and size before downloading'}
                onClick={() => setConfirm('download')}>
                <Download className="h-4 w-4" />Download{shownRelease ? ` (${fmtMB(shownRelease.size)})` : ''}
              </button>
            )}
            {downloading && (
              <button className={`btn-danger ${btnCls}`} disabled={busy !== ''}
                onClick={() => void run('cancel', () => api.openskyCancelDownload(),
                  'Download cancelled, Sir. Nothing was installed.')}>
                <Square className="h-4 w-4" />{busy === 'cancel' ? 'Cancelling…' : 'Cancel download'}
              </button>
            )}
            {!installed && dl?.state === 'ready' && (
              <button className={`btn-primary ${btnCls}`}
                disabled={busy !== '' || dl.verified === false}
                title={dl.verified === false
                  ? 'Checksum did not verify, Sir — download again instead of installing'
                  : 'Run the downloaded Opensky installer — you confirm first'}
                onClick={() => setConfirm('install')}>
                <Play className="h-4 w-4" />Install Opensky
              </button>
            )}
            {installed && (
              <button className={`btn-ghost ${btnCls}`} disabled={busy !== ''}
                onClick={() => void run('open', () => api.openskyOpen(),
                  'Opensky opened, Sir. Press Ctrl+Space for its voice bar.')}>
                {busy === 'open' ? <Loader2 className="h-4 w-4 animate-spin" /> : <ExternalLink className="h-4 w-4" />}
                Open Opensky
              </button>
            )}
            {installed && !skydiveActive && (
              <button className={`btn-primary ${btnCls}`} disabled={busy !== ''}
                onClick={() => void doSwitch('opensky')}
                title="Make Opensky the active engine (ULTRON stays installed and ready)">
                <Rocket className="h-4 w-4" />Switch to Skydive Mode
              </button>
            )}
            {skydiveActive && (
              <button className={`btn-primary ${btnCls}`} disabled={busy !== ''}
                onClick={() => void doSwitch('ultron')}
                title="Make ULTRON the active engine again">
                <Check className="h-4 w-4" />Back to ULTRON
              </button>
            )}
          </div>
          {!installed && !shownRelease && !downloading && (
            <p className="mt-2 text-[11px] text-slate-500">
              Step 1: Check latest (about 192 MB for v0.9.13). Step 2: Download. Step 3: Install.
              Each step asks you first, Sir.
            </p>
          )}
        </>
      )}

      {notice && (
        <p className={`mt-3 rounded-xl border px-3 py-2.5 text-xs leading-relaxed ${notice.kind === 'ok'
          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
          : notice.kind === 'warn'
            ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
            : 'border-rose-500/30 bg-rose-500/10 text-rose-200'}`}>
          {notice.text}
        </p>
      )}

      {!compact && (
        <div className="mt-4 space-y-3 border-t border-slate-700/60 pt-4 text-sm leading-relaxed text-slate-300">
          <p className="flex gap-2">
            <Keyboard className="mt-0.5 h-4 w-4 shrink-0 text-violet-300" />
            <span><b className="text-white">How to use, Sir:</b> press <b>Ctrl+Space</b> anywhere,
              talk normally, and Opensky watches the screen and does the task live.
              {variant === 'settings' && <> ULTRON’s own hotkey is <b>Ctrl+Alt+Space</b>;
                Opensky’s is <b>Ctrl+Space</b> — they do not clash.</>}
            </span>
          </p>
          <div>
            <p className="flex gap-2 font-semibold text-white">
              <Mic className="mt-0.5 h-4 w-4 shrink-0 text-violet-300" />
              First-time setup inside Opensky — pick one, Sir:
            </p>
            <ul className="mt-1.5 list-disc space-y-1.5 pl-9 text-[13px]">
              <li><b>ChatGPT sign-in</b> — easiest. Usage counts toward your ChatGPT plan limits;
                your voice and screen go to OpenAI while it works.</li>
              <li><b>Gemini API key</b> — Gemini Live streams your mic + screen to Google live.
                Fast, but it is live streaming, Sir — only while a session runs.</li>
              <li><b>Local model (about 1.9 GB download)</b> — private, stays on this PC,
                no account. Slower on this laptop, but nothing leaves the machine.</li>
            </ul>
          </div>
          <p className="flex gap-2 text-[13px]">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
            <span><b className="text-white">Safety &amp; privacy:</b> Opensky asks approval before
              risky actions — read before you approve, Sir. Press <b>Stop</b> or <b>Esc</b> any time
              to halt it. Cloud choices send screen/voice to that provider only during a session;
              the local choice keeps everything on this PC. Opensky auto-updates itself
              (about 130–190 MB per update), so keep some disk space free.</span>
          </p>
        </div>
      )}

      <p className="mt-3 border-t border-slate-700/50 pt-2.5 text-[11px] text-slate-500">
        Opensky by Saad Kamal · MIT License ·{' '}
        <a href={repoUrl} target="_blank" rel="noreferrer"
          className="font-medium text-cyan-300 hover:underline">
          github.com/saadkamal/opensky
        </a>
        {compact && <> · Ctrl+Space voice bar · Stop/Esc halts it</>}
      </p>

      {/* Explicit approval dialogs */}
      {confirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          role="dialog" aria-modal="true"
          aria-label={confirm === 'download' ? 'Confirm Opensky download' : 'Confirm Opensky install'}
          onClick={() => setConfirm(null)}>
          <div className="glass hud-panel w-full max-w-md p-5" onClick={e => e.stopPropagation()}>
            <div className="flex items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-violet-400/15 text-violet-300 ring-1 ring-violet-400/50">
                {confirm === 'download' ? <Download className="h-5 w-5" /> : <Play className="h-5 w-5" />}
              </span>
              <div className="min-w-0">
                <h2 className="text-base font-bold text-white">
                  {confirm === 'download' ? 'Download Opensky, Sir?' : 'Install Opensky, Sir?'}
                </h2>
                {confirm === 'download' ? (
                  <div className="mt-2 space-y-2 text-sm leading-relaxed text-slate-300">
                    <p>
                      This downloads the <b>official Opensky installer from GitHub</b>
                      {shownRelease ? <> — v{String(shownRelease.version).replace(/^v/i, '')},
                        {' '}{fmtMB(shownRelease.size)}
                        {shownRelease.asset_name ? <> (<span className="break-all font-mono text-xs">{shownRelease.asset_name}</span>)</> : null}</> : null}.
                      The installer is signed, and ULTRON verifies its SHA-256 checksum
                      {shownRelease?.sha256 ? <> (<span className="break-all font-mono text-xs text-cyan-200">{shortSha(shownRelease.sha256)}</span>)</> : null}
                      {' '}before you can install.
                    </p>
                    <p>
                      Downloading installs nothing, Sir — Install is a separate step you approve later.
                      After installing, Opensky auto-updates itself (about 130–190 MB per update).
                    </p>
                  </div>
                ) : (
                  <div className="mt-2 space-y-2 text-sm leading-relaxed text-slate-300">
                    <p>
                      This runs the downloaded official Opensky installer
                      {dl?.version ? <> (v{String(dl.version).replace(/^v/i, '')})</> : null} on this PC, Sir.
                      {dl?.verified === true
                        ? ' Its SHA-256 checksum already verified ✓ against the official release.'
                        : ' The backend did not report a checksum result for this download.'}
                    </p>
                    <p>
                      Windows may show its own permission prompt — that is normal for an installer.
                      ULTRON itself is not removed or changed; you can switch back any time.
                    </p>
                  </div>
                )}
              </div>
            </div>
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <button className="btn-ghost" onClick={() => setConfirm(null)} autoFocus>
                <X className="h-4 w-4" />Not now
              </button>
              <button className="btn-primary" disabled={busy !== ''}
                onClick={confirm === 'download' ? doDownload : doInstall}>
                {confirm === 'download'
                  ? <><Download className="h-4 w-4" />Yes, download it</>
                  : <><Play className="h-4 w-4" />Yes, install it</>}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
