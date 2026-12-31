import { useCallback, useEffect, useState } from 'react'
import { Activity, Cloud, Copy, KeyRound, Mic, PlugZap, Save, ShieldAlert, Square, Volume2 } from 'lucide-react'
import { api, errMsg, API_BASE } from '../api'
import type { BrainEnginePref, BrainSummary, Diagnostics, GeminiStatus, OperatorMode, Provider, ProvidersStatus, SelfTest, Settings, TestProviderResult, TtsVoice } from '../types'
import { speakText, stopSpeaking } from '../voice'
import { PageHead, Loading, ErrorBox } from '../components/ui'
import { GeminiCard } from '../components/status'
import { GeminiSwitchBanner } from '../components/setup'
import { ProviderStatusCards, providerFailHint } from '../components/providerCards'
import OpenskyCard from '../components/OpenskyCard'
import CallMeCard from '../components/CallMeCard'

const FALLBACK_VOICES: TtsVoice[] = [
  { id: 'en-GB-RyanNeural', label: 'Ryan — British, masculine (recommended)', lang: 'en-GB', tamil: false, default: true },
  { id: 'en-GB-ThomasNeural', label: 'Thomas — British, masculine', lang: 'en-GB', tamil: false },
  { id: 'en-GB-SoniaNeural', label: 'Sonia — British, feminine', lang: 'en-GB', tamil: false },
  { id: 'ta-IN-ValluvarNeural', label: 'Valluvar — Tamil, masculine', lang: 'ta-IN', tamil: true },
  { id: 'ta-IN-PallaviNeural', label: 'Pallavi — Tamil, feminine', lang: 'ta-IN', tamil: true },
]

/** Diagnostics are shown/copied as JSON: strip anything that could be a
 *  secret value first (key_saved Yes/No is kept). Defence in depth — the
 *  backend should never send key values at all. */
const sanitizeDiag = (value: unknown): unknown => {
  if (Array.isArray(value)) return value.map(sanitizeDiag)
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      if (k !== 'key_saved' && /(api[_-]?key|secret|token|password|credential)/i.test(k)) continue
      out[k] = sanitizeDiag(v)
    }
    return out
  }
  return value
}

const normalize = (s: Settings): Settings => ({
  ...s,
  vision_model: s.vision_model ?? '',
  operator_provider: s.operator_provider ?? '',
  operator_mode: s.operator_mode === 'auto' ? 'auto' : 'ask',
  operator_max_steps: s.operator_max_steps ?? 20,
  tts_voice: s.tts_voice || 'en-GB-RyanNeural',
  speech_lang: s.speech_lang === 'ta-IN' ? 'ta-IN' : 'en-IN',
  brain_autostart: !!s.brain_autostart,
  brain_engine: s.brain_engine === 'gpu' ? 'gpu' : 'cpu',
})

export default function SettingsPage() {
  const [providers, setProviders] = useState<Provider[]>([])
  const [settings, setSettings] = useState<Settings | null>(null)
  const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const [test, setTest] = useState<TestProviderResult | null>(null)
  const [gemini, setGemini] = useState<GeminiStatus | null>(null)
  const [geminiTest, setGeminiTest] = useState<TestProviderResult | null>(null)
  const [geminiTesting, setGeminiTesting] = useState(false)
  const [bannerBusy, setBannerBusy] = useState(false)
  const [bannerResult, setBannerResult] = useState<TestProviderResult | null>(null)
  const [bannerError, setBannerError] = useState('')
  const [providersStatus, setProvidersStatus] = useState<ProvidersStatus | null>(null)
  const [brainSummary, setBrainSummary] = useState<BrainSummary | null>(null)
  const [providerTests, setProviderTests] = useState<Record<string, TestProviderResult>>({})
  const [testingProvider, setTestingProvider] = useState('')
  const [busy, setBusy] = useState('')
  const [diag, setDiag] = useState<Diagnostics | null>(null)
  const [selfTest, setSelfTest] = useState<SelfTest | null>(null)
  const [diagMsg, setDiagMsg] = useState('')
  const [voices, setVoices] = useState<TtsVoice[]>(FALLBACK_VOICES)
  const [voiceNote, setVoiceNote] = useState('')
  const [testingVoice, setTestingVoice] = useState(false)

  const load = useCallback(async () => {
    try {
      const [p, s, v] = await Promise.all([
        api.providers(), api.settings(),
        api.ttsVoices().catch(() => null),
      ])
      setProviders(Array.isArray(p) ? p : []); setSettings(normalize(s))
      if (v?.voices?.length) setVoices(v.voices)
    } catch (e) { setError(errMsg(e)) }
  }, [])
  useEffect(() => { load() }, [load])
  // Diagnostics power the provider/Ollama status list; load quietly, panel below can reload.
  useEffect(() => { api.diagnostics().then(setDiag).catch(() => {}) }, [])
  const loadGemini = useCallback(() => {
    api.status().then(st => {
      setGemini(st.gemini ?? null)
      // Optional on older backends: cards fall back to /api/providers.
      setProvidersStatus(st.providers_status ?? null)
      setBrainSummary(st.brain ?? null)
    }).catch(() => { /* cards fall back to providers */ })
  }, [])
  useEffect(() => { loadGemini() }, [loadGemini])
  const testGemini = async () => {
    if (geminiTesting) return
    setGeminiTesting(true)
    try {
      const model = settings && (settings.operator_provider === 'gemini' || !settings.operator_provider)
        ? (settings.vision_model || undefined) : undefined
      const result = await api.testProvider('gemini', model)
      setGeminiTest(result)
      setProviderTests(prev => ({ ...prev, gemini: result }))
    } catch (e) {
      const result: TestProviderResult = { ok: false, provider: 'gemini', message: errMsg(e),
        hint: 'Run setup-gemini.bat, restart the backend, then test again, Sir.' }
      setGeminiTest(result)
      setProviderTests(prev => ({ ...prev, gemini: result }))
    } finally { setGeminiTesting(false); loadGemini(); load() }
  }
  /** Banner one-click: save Operator = Gemini (vision model back to the
   *  Gemini default) using the current settings form, then test. */
  const applyGeminiOperatorAndTest = async () => {
    if (!settings || bannerBusy || geminiTesting) return
    setBannerBusy(true); setBannerError('')
    try {
      const saved = await api.saveSettings({ ...settings, operator_provider: 'gemini', vision_model: '' })
      setSettings(normalize(saved))
      let result: TestProviderResult
      try { result = await api.testProvider('gemini') }
      catch (e) {
        result = { ok: false, provider: 'gemini', message: errMsg(e),
          hint: 'Operator is saved as Gemini, Sir. Run setup-gemini.bat, restart the backend, then test again.' }
      }
      setGeminiTest(result)
      setProviderTests(prev => ({ ...prev, gemini: result }))
      setBannerResult(result)
      loadGemini()
    } catch (e) {
      setBannerError(`Could not switch Operator to Gemini, Sir: ${errMsg(e)}`)
    } finally { setBannerBusy(false) }
  }

  /** Provider card Test: generalised test-provider for that provider.
   *  Passes the saved vision model only when testing the current
   *  Operator; otherwise the backend picks that provider's default. */
  const testProviderCard = async (id: string) => {
    if (testingProvider || bannerBusy || geminiTesting) return
    setTestingProvider(id)
    try {
      const operatorEffectiveNow = settings ? (settings.operator_provider || settings.provider) : ''
      const model = settings && id === operatorEffectiveNow
        ? (settings.vision_model || undefined) : undefined
      const result = await api.testProvider(id, model)
      setProviderTests(prev => ({ ...prev, [id]: result }))
      if (id === 'gemini') setGeminiTest(result)
    } catch (e) {
      const result: TestProviderResult = { ok: false, provider: id, message: errMsg(e),
        hint: providerFailHint(id) }
      setProviderTests(prev => ({ ...prev, [id]: result }))
      if (id === 'gemini') setGeminiTest(result)
    } finally {
      setTestingProvider('')
      loadGemini()
      // Refresh configured flags without resetting the settings form.
      api.providers().then(p => { if (Array.isArray(p)) setProviders(p) }).catch(() => { /* keep last list */ })
    }
  }

  const current = providers.find(p => p.id === settings?.provider)
  const operatorEffective = settings ? (settings.operator_provider || settings.provider) : ''
  const operatorCurrent = providers.find(p => p.id === operatorEffective)
  // Key saved but Operator not on Gemini = the missed selection. Falls
  // back to the providers configured flag if /api/status has no gemini block.
  const geminiKeySaved = gemini?.key_saved ?? providers.find(p => p.id === 'gemini')?.configured
  const showGeminiBanner = geminiKeySaved === true && !!operatorEffective && operatorEffective !== 'gemini'
  const save = async () => {
    if (!settings) return
    setBusy('save'); setNotice(''); setError('')
    try { const s = await api.saveSettings(settings); setSettings(normalize(s)); setNotice(s.brain_autostart === settings.brain_autostart && (s.brain_engine === settings.brain_engine || (!s.brain_engine && settings.brain_engine === 'cpu')) ? 'Settings saved. Brain engine choice applies on the next brain start (restart the brain if it is running).' : 'Settings saved, Sir — but this backend did not confirm brain auto-start/engine; it may need the newer backend build.'); loadGemini() }
    catch (e) { setError(errMsg(e)) } finally { setBusy('') }
  }
  const testConn = async (target: 'chat' | 'operator' = 'chat') => {
    if (!settings) return
    setBusy(`test-${target}`); setTest(null); setError('')
    try {
      setTest(target === 'operator'
        ? await api.testProvider(operatorEffective,
            settings.vision_model || operatorCurrent?.default_vision_model)
        : await api.testProvider())
    } catch (e) { setTest({ ok: false, message: errMsg(e) }) } finally { setBusy('') }
  }
  const testVoice = async () => {
    if (!settings || testingVoice) return
    const voice = settings.tts_voice || 'en-GB-RyanNeural'
    const sample = voice.startsWith('ta-')
      ? 'வணக்கம் Sir. ULTRON குரல் சோதனை. நான் உங்களுக்கு உதவ தயார்.'
      : 'At your service, Sir. ULTRON voice check. English and Tamil are ready.'
    setTestingVoice(true)
    setVoiceNote('Asking the neural voice service, Sir…')
    try {
      await api.tts(sample, voice)
      setVoiceNote('Neural voice reached, Sir — playing it now. Press Save settings to keep this voice.')
    } catch (e) {
      setVoiceNote(`Neural voice unavailable, Sir (${errMsg(e)}). Trying the built-in offline voice fallback…`)
    }
    try {
      await speakText(sample, {
        voice,
        onEnd: () => setTestingVoice(false),
        onNote: note => { setVoiceNote(note); setTestingVoice(false) },
      })
      // speakText resolves when playback starts; onEnd clears the busy state.
      window.setTimeout(() => setTestingVoice(false), 15000)
    } catch (e) {
      setVoiceNote(`Voice test failed, Sir: ${errMsg(e)}`)
      setTestingVoice(false)
    }
  }
  const loadDiag = async () => {
    setBusy('diag'); setDiagMsg('')
    try { setDiag(await api.diagnostics()); setDiagMsg('Diagnostics loaded.') }
    catch (e) { setDiagMsg(errMsg(e)) } finally { setBusy('') }
  }
  const copyDiag = async () => {
    if (!diag) return
    const text = JSON.stringify(sanitizeDiag(diag), null, 2)
    try { await navigator.clipboard.writeText(text); setDiagMsg('Diagnostics JSON copied — paste it wherever you need it.') }
    catch { setDiagMsg('Copy failed (browser blocked clipboard). Select the JSON below and copy it manually.') }
  }

  return <div>
    <PageHead title="Settings" sub="Chat brain, Operator vision, voice and mic language, Sir. API keys never go in this page."/>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    {settings === null && !error ? <Loading label="Loading settings…"/> : settings && <>
    <GeminiSwitchBanner prompt={showGeminiBanner} busy={bannerBusy}
      result={bannerResult} error={bannerError}
      onApplyTest={() => void applyGeminiOperatorAndTest()}
      onDismissResult={() => setBannerResult(null)} />
    <div className="glass p-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div><label className="label">Chat provider</label>
          <select className="input" value={settings.provider} onChange={e => {
            const p = providers.find(x => x.id === e.target.value)
            setSettings({ ...settings, provider: e.target.value, model: p?.default_model || p?.models?.[0] || settings.model, vision_model: settings.operator_provider ? settings.vision_model : '' })
          }}>
            {providers.length === 0 && <option value={settings.provider}>{settings.provider || '(none returned)'}</option>}
            {providers.map(p => <option key={p.id} value={p.id}>{p.name}{p.id === 'ultron-brain' ? (p.configured ? ' — downloaded ✓' : ' — download on Brain page') : p.configured ? ' — key configured ✓' : ' — no key yet'}</option>)}
          </select>
          {current && <p className="mt-2"><span className={`badge ring-1 ${current.configured ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40' : 'bg-amber-400/15 text-amber-300 ring-amber-400/40'}`}>
            {current.id === 'ultron-brain'
              ? (current.configured ? 'Brain downloaded — start it on the ULTRON Brain page' : 'Brain not downloaded yet — open the ULTRON Brain page (free, no key). Until then: LOCAL DEMO mode')
              : current.configured ? 'Configured in backend/.env' : 'Not configured — ULTRON runs in LOCAL DEMO / demo planner mode'}</span></p>}
        </div>
        <div><label className="label">Chat model</label>
          {current?.models?.length ?
            <select className="input" value={settings.model} onChange={e => setSettings({ ...settings, model: e.target.value })}>
              {!current.models.includes(settings.model) && settings.model && <option value={settings.model}>{settings.model}</option>}
              {current.models.map(m => <option key={m} value={m}>{m}</option>)}
            </select> :
            <input className="input" placeholder="model name" value={settings.model} onChange={e => setSettings({ ...settings, model: e.target.value })}/>}
        </div>
        <div><label className="label">Operator provider (sees your screen)</label>
          <select className="input" value={settings.operator_provider ?? ''}
            onChange={e => setSettings({ ...settings, operator_provider: e.target.value, vision_model: '' })}>
            <option value="">Same as Chat provider{current ? ` (currently ${current.name})` : ''}</option>
            {providers.map(p => <option key={p.id} value={p.id}>
              {p.name} — {p.cloud ? 'cloud' : 'local'}{p.id === 'gemini' ? ' · fast vision' : ''}{p.configured ? ' ✓' : p.id === 'ultron-brain' ? ' (download on Brain page)' : ' (not configured)'}
            </option>)}
          </select>
          <p className="mt-1.5 text-xs text-slate-500">
            Hybrid mode: keep Chat on ULTRON Brain for private local chat, and set
            Operator to Google Gemini for Skydive-like screenshot speed.
          </p>
          {operatorCurrent?.cloud ? (
            <p className="mt-2 flex gap-2 rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-2 text-xs leading-relaxed text-amber-100">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
              <span><b>Cloud Operator privacy:</b> every Operator screenshot
              (1280px JPEG) plus the goal/step context will be sent to
              {' '}{operatorCurrent.name} for planning. It needs internet.
              Switch Operator to ULTRON Brain for fully local vision.</span>
            </p>
          ) : (
            <p className="mt-2 text-xs text-emerald-300">
              Local Operator vision: screenshots stay on this PC.
            </p>
          )}
        </div>
        <div><label className="label">Operator vision model</label>
          <input className="input" list="vision-models" value={settings.vision_model ?? ''}
            placeholder={operatorCurrent?.default_vision_model ? `Default: ${operatorCurrent.default_vision_model}` : 'Leave empty to use the Operator provider default'}
            onChange={e => setSettings({ ...settings, vision_model: e.target.value })}/>
          <datalist id="vision-models">{(operatorCurrent?.vision_models || []).map(m => <option key={m} value={m}/>)}</datalist>
          <p className="mt-1.5 text-xs text-slate-500">
            Empty = {operatorCurrent?.name || 'Operator provider'} default
            {operatorCurrent?.default_vision_model ? ` (${operatorCurrent.default_vision_model})` : ''}.
            {operatorEffective === 'gemini'
              ? ' Gemini default is gemini-3.5-flash-lite for speed; gemini-3.6-flash is stronger. If AI Studio shows a different exact model ID for your account, type it here.'
              : operatorEffective === 'ultron-brain'
                ? ' For ULTRON Brain use qwen2.5-vl-3b (fast default) or qwen2.5-vl-7b (smarter, slower, 16 GB RAM) — download/start it on the Brain page.'
                : operatorEffective === 'ollama'
                  ? ' For Ollama use a vision model such as qwen2.5vl or llava — a text-only model cannot see the screen.'
                  : ' A text-only model cannot see the screen.'}
          </p>
        </div>
        <div className="grid grid-cols-2 gap-4">
          <div><label className="label">Operator default mode</label>
            <select className="input" value={settings.operator_mode} onChange={e => setSettings({ ...settings, operator_mode: e.target.value as OperatorMode })}>
              <option value="ask">Ask every step (safest)</option>
              <option value="auto">Auto (ask only for risky)</option>
            </select></div>
          <div><label className="label">Operator max steps</label>
            <input type="number" min={1} max={100} className="input" value={settings.operator_max_steps}
              onChange={e => setSettings({ ...settings, operator_max_steps: Math.max(1, Math.min(100, Number(e.target.value) || 1)) })}/></div>
        </div>
        <div className="md:col-span-2"><label className="label">Workspace root (folder ULTRON may browse)</label>
          <input className="input font-mono" placeholder="C:\Users\mouli\Documents\ULTRON" value={settings.workspace_root}
            onChange={e => setSettings({ ...settings, workspace_root: e.target.value })}/></div>
      </div>
      <div className="mt-6 border-t border-slate-700/60 pt-5">
        <h2 className="flex items-center gap-2 font-semibold text-white">
          <Volume2 className="h-5 w-5 text-violet-300" />Voice — “Sir”, English + Tamil
        </h2>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div><label className="label">Spoken voice (edge-tts neural voice)</label>
            <select className="input" value={settings.tts_voice}
              onChange={e => setSettings({ ...settings, tts_voice: e.target.value })}>
              {voices.map(v => <option key={v.id} value={v.id}>{v.label} · {v.id}</option>)}
            </select>
            <p className="mt-1.5 text-xs text-slate-500">
              Ryan is the Jarvis-like British default. Tamil-script replies
              automatically use Valluvar/Pallavi. Neural speech needs
              internet (Microsoft voice service, no API key); chat and the
              local brain stay offline, and the app falls back to a built-in
              voice if the neural voice is unreachable.
            </p>
          </div>
          <div><label className="label">Microphone language</label>
            <select className="input" value={settings.speech_lang}
              onChange={e => setSettings({ ...settings, speech_lang: e.target.value })}>
              <option value="en-IN">English + Tanglish (en-IN) — recommended for “chrome open pannu”</option>
              <option value="ta-IN">Tamil script dictation (ta-IN)</option>
            </select>
            <p className="mt-1.5 text-xs text-slate-500">
              Wake phrases are English (“Hey Ultron”, “Daddy is home”) in both
              modes. Wake listening is OFF by default in the HUD and pet;
              turn it on only when you want ULTRON listening for those phrases.
            </p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <button className="btn-ghost" disabled={testingVoice} onClick={() => void testVoice()}>
            <Volume2 className="h-4 w-4" />{testingVoice ? 'Speaking…' : 'Test voice'}
          </button>
          <button className="btn-ghost" onClick={() => { stopSpeaking(); setTestingVoice(false) }}>
            <Square className="h-4 w-4" />Stop speaking
          </button>
          <span className="inline-flex items-center gap-1.5 text-xs text-slate-500">
            <Mic className="h-4 w-4" />HUD wake listening may use Edge/Chrome online speech recognition; pet wake listening is local phrase-only.
          </span>
        </div>
        {voiceNote && <p className="mt-3 text-sm text-slate-300">{voiceNote}</p>}
      </div>

      <div className="mt-5 flex flex-wrap gap-2">
        <button className="btn-primary" disabled={busy === 'save'} onClick={save}><Save className="h-4 w-4"/>{busy === 'save' ? 'Saving…' : 'Save settings'}</button>
        <button className="btn-ghost" disabled={busy === 'test-chat'} onClick={() => void testConn('chat')}><PlugZap className="h-4 w-4"/>{busy === 'test-chat' ? 'Testing…' : 'Test Chat provider'}</button>
        <button className="btn-ghost" disabled={busy === 'test-operator'} onClick={() => void testConn('operator')}>
          {operatorCurrent?.cloud ? <Cloud className="h-4 w-4" /> : <PlugZap className="h-4 w-4" />}
          {busy === 'test-operator' ? 'Testing…' : `Test Operator provider${operatorCurrent ? ` (${operatorCurrent.name})` : ''}`}
        </button>
      </div>
      {notice && <p className="mt-3 text-sm text-emerald-300">{notice}</p>}
      {test && <div className={`mt-4 rounded-xl border px-4 py-3 text-sm ${test.ok ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200' : 'border-rose-500/30 bg-rose-500/10 text-rose-200'}`}>
        {test.ok ? '✓ ' : '✗ '}{test.message || (test.ok ? 'Provider responded.' : 'Provider test failed.')}
        {(test.provider || test.model) && <span className="text-slate-400"> ({test.provider}{test.model ? ` / ${test.model}` : ''})</span>}
        {(test.text_ok != null || test.vision_ok != null) && <span className="mt-1 block">
          Text: {test.text_ok == null ? 'not reported' : test.text_ok ? 'pass ✓' : 'FAIL ✗'} ·
          Vision: {test.vision_ok == null ? 'not reported' : test.vision_ok ? 'pass ✓' : 'FAIL ✗'}
          {test.tested_at ? ` · tested ${new Date(test.tested_at).toLocaleString()}` : ''}</span>}
        {test.hint && <span className="mt-1 block text-amber-200">Hint: {test.hint}</span>}
      </div>}
      <p className="mt-4 text-xs text-slate-500">Backend URL this frontend talks to: <span className="font-mono text-slate-300">{API_BASE}</span> — change it via <span className="font-mono">VITE_API_BASE</span> in <span className="font-mono">frontend/.env</span>, then restart the frontend.</p>
    </div>

    <div className="glass hud-panel mt-5 p-5">
      <h2 className="flex flex-wrap items-center gap-2 font-semibold text-white">
        <Cloud className="h-5 w-5 text-amber-300"/>Gemini status
        <span className="text-xs font-normal text-slate-500">key value is never shown here, Sir — only Yes/No</span>
      </h2>
      <div className="mt-3">
        <GeminiCard gemini={gemini}
          keySavedFallback={providers.find(p => p.id === 'gemini')?.configured}
          operatorProvider={operatorEffective}
          operatorModel={settings.vision_model || operatorCurrent?.default_vision_model}
          onTest={() => void testGemini()} testing={geminiTesting} testResult={geminiTest} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-700/60 pt-4">
        <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-200"
          title="When ON, ULTRON starts the downloaded local brain by itself every launch">
          <input type="checkbox" className="h-4 w-4 accent-cyan-400"
            checked={!!settings.brain_autostart}
            onChange={e => setSettings({ ...settings, brain_autostart: e.target.checked })}/>
          Auto-start ULTRON Brain when ULTRON launches
        </label>
        <span className="text-xs text-slate-500">Press “Save settings” above to keep this. Only works once the brain is downloaded.</span>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-700/60 pt-4">
        <span className="text-sm text-slate-200">ULTRON Brain engine:</span>
        <span className="inline-flex overflow-hidden rounded-xl ring-1 ring-slate-600" role="group" aria-label="Brain engine">
          {(['cpu', 'gpu'] as BrainEnginePref[]).map(pref => (
            <button key={pref} type="button" aria-pressed={settings.brain_engine === pref}
              onClick={() => setSettings({ ...settings, brain_engine: pref })}
              className={`px-4 py-2 text-sm font-semibold transition ${settings.brain_engine === pref
                ? 'bg-cyan-400/20 text-cyan-200' : 'bg-slate-950/50 text-slate-400 hover:text-slate-200'}`}>
              {pref === 'cpu' ? 'CPU (safe)' : 'GPU · Intel Arc'}
            </button>
          ))}
        </span>
        <span className="text-xs text-slate-500">
          Press “Save settings” above to keep this. Applies on the next brain start —
          restart the brain if it is running. GPU falls back to CPU if Arc cannot run it;
          the Brain page shows the engine actually running plus a Benchmark speed test.
        </span>
      </div>
    </div>

    <div className="glass hud-panel mt-5 p-5">
      <h2 className="flex flex-wrap items-center gap-2 font-semibold text-white">
        <PlugZap className="h-5 w-5 text-cyan-300"/>Provider status
        <span className="text-xs font-normal text-slate-500">key saved Yes/No only, Sir — key values are never shown</span>
      </h2>
      <div className="mt-4">
        <ProviderStatusCards providersStatus={providersStatus} providers={providers}
          chatProvider={settings.provider} operatorProvider={operatorEffective}
          chatModel={settings.model} visionModel={settings.vision_model || operatorCurrent?.default_vision_model}
          brainState={brainSummary?.state} brainRunningModel={brainSummary?.running_model}
          geminiLastTest={gemini?.last_test}
          results={providerTests} testingId={testingProvider}
          disabled={bannerBusy || geminiTesting}
          onTest={id => void testProviderCard(id)} />
      </div>
      <p className="mt-4 text-sm text-slate-400">
        Ollama (local, optional): {providers.some(p => p.id.toLowerCase().includes('ollama'))
          ? (diag
            ? diag.ollama_reachable === true
              ? 'reachable ✓ — select it above for Chat/Operator if you use it.'
              : diag.ollama_reachable === false
                ? 'not reachable — is the Ollama app running?'
                : 'reachability unknown — load diagnostics below to check.'
            : 'load diagnostics below to check reachability.')
          : 'not returned by this backend.'}
      </p>
    </div>

    <div className="mt-5">
      <OpenskyCard variant="settings" />
      <p className="mt-2 px-1 text-xs leading-relaxed text-slate-500">
        Hotkeys, Sir: ULTRON <b className="text-slate-300">Ctrl+Alt+Space</b> · Opensky <b className="text-slate-300">Ctrl+Space</b>.
        Opensky is optional — ULTRON works fully without it, and switching engines never removes ULTRON.
      </p>
    </div>

    <div className="mt-5">
      <CallMeCard variant="full" />
    </div>

    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><Cloud className="h-5 w-5 text-cyan-300"/>Fast cloud Operator: Gemini — private local Chat can stay</h2>
      <p className="mt-3 text-sm leading-relaxed text-slate-300">
        <b className="text-cyan-200">Gemini Premium is not an API key, Sir.</b>
        The subscription and the Gemini API are separate. Create a free API
        key in <b>Google AI Studio</b> with the same Google account, then run
        <span className="font-mono text-cyan-200"> setup-gemini.bat</span> in the
        ULTRON folder and paste the key only into its hidden prompt. It saves
        <span className="font-mono"> GEMINI_API_KEY</span> in
        <span className="font-mono"> backend\.env</span> without printing it.
      </p>
      <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm leading-relaxed text-slate-300">
        <li>Google AI Studio → create/get an API key (same Google account as Gemini Premium).</li>
        <li>Double-click <span className="font-mono text-cyan-200">setup-gemini.bat</span>, paste the key into the hidden prompt, press Enter.</li>
        <li>Close the Backend window, start ULTRON again, open Settings.</li>
        <li>Keep <b>Chat provider = ULTRON Brain</b> for private local chat. Set <b>Operator provider = Google Gemini</b>, leave vision model empty for <span className="font-mono">gemini-3.5-flash-lite</span>, Save, then press <b>Test Operator provider</b>.</li>
      </ol>
      <p className="mt-3 text-sm leading-relaxed text-slate-300">
        Free-tier API limits apply separately from Gemini Premium. AI Studio
        may offer monthly API credits to claim for eligible AI Pro/Premium
        accounts — check inside AI Studio; ULTRON cannot promise eligibility.
        Cloud Operator is faster and needs internet; screenshots leave this
        PC to Google. The local ULTRON Brain remains the private fallback.
      </p>
      <p className="mt-3 text-sm text-amber-200">
        Never paste an API key into this frontend, chat, or screenshots.
        The hidden setup prompt / backend <span className="font-mono">.env</span> on your PC is the only place it belongs.
      </p>
      <div className="mt-4 border-t border-slate-700/60 pt-4 text-sm leading-relaxed text-slate-300">
        <h3 className="flex items-center gap-2 font-semibold text-white"><KeyRound className="h-4 w-4 text-cyan-300" />Local / other alternatives</h3>
        <p className="mt-2">
          <b className="text-cyan-200">ULTRON Brain:</b> download once on the Brain page and press Start.
          No Ollama, no API key, works offline. If Operator provider is “Same as Chat”
          or ULTRON Brain, Qwen2.5-VL powers local Operator vision; if Operator is
          Gemini, starting the local brain will not overwrite Gemini Operator.
        </p>
        <p className="mt-2">
          Ollama and other API-key providers still work. For Ollama vision use
          <span className="font-mono"> qwen2.5vl</span> or <span className="font-mono">llava</span>;
          put keys only in <span className="font-mono">backend\.env</span>, restart the backend,
          then use the Test buttons above. Without a configured Operator provider,
          ULTRON clearly labels the scripted DEMO planner instead of pretending.
        </p>
      </div>
    </div>


    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><KeyRound className="h-5 w-5 text-emerald-300"/>Security — keys stay separated, Sir</h2>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-300">
        <li>API keys live only in <span className="font-mono">backend\.env</span> on this PC — never in the HUD, pet, logs or chat.</li>
        <li>ULTRON only ever shows “key saved: Yes/No”, never the key value. Logs and diagnostics redact secrets.</li>
        <li>Safe Lab dry-runs execute nothing. Real runs still need Ask-mode approval for risky steps.</li>
      </ul>
      <button className="btn-primary mt-3" onClick={async () => { try { setSelfTest(await api.selfTest()) } catch { setSelfTest(null) } }}>Run self test</button>
      {selfTest && <div className="mt-3 text-sm text-slate-300">
        <p className="font-semibold text-white">Self test {selfTest.score}</p>
        <ul className="mt-1 space-y-1">{selfTest.checks.map(c => <li key={c.name}>{c.ok ? '✓' : '○'} {c.name}: {c.detail}</li>)}</ul>
      </div>}
    </div>

    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><Activity className="h-5 w-5 text-violet-300"/>Diagnostics</h2>
      <p className="mt-1 text-sm text-slate-400">Backend version, Python, operator and provider status — handy when something is not working.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn-primary" disabled={busy === 'diag'} onClick={loadDiag}><Activity className="h-4 w-4"/>{busy === 'diag' ? 'Loading…' : 'Load diagnostics'}</button>
        <button className="btn-ghost" disabled={!diag} title={diag ? 'Copy diagnostics JSON to clipboard' : 'Load diagnostics first'} onClick={copyDiag}><Copy className="h-4 w-4"/>Copy diagnostics JSON</button>
      </div>
      {diagMsg && <p className="mt-3 text-sm text-slate-300">{diagMsg}</p>}
      {diag && <>
        <div className="mt-4 grid gap-2 text-sm text-slate-300 sm:grid-cols-2">
          <div><span className="text-slate-500">ULTRON version: </span>{diag.version || '—'}</div>
          <div><span className="text-slate-500">Python: </span>{diag.python || '—'}</div>
          <div><span className="text-slate-500">Platform: </span>{diag.platform || '—'}</div>
          <div><span className="text-slate-500">Database: </span>{diag.database || '—'}</div>
          <div><span className="text-slate-500">Operator: </span>{diag.operator ? (diag.operator.available ? `available${diag.operator.mock ? ' (MOCK test screen)' : ''}` : `unavailable${diag.operator.reason ? ` — ${diag.operator.reason}` : ''}`) : '—'}</div>
          <div><span className="text-slate-500">Chat provider: </span>{diag.provider ? `${diag.provider.selected || '—'}${diag.provider.model ? ` / ${diag.provider.model}` : ''} · ${diag.provider.configured ? 'configured' : 'not configured'}${diag.provider.cloud ? ' · cloud' : ' · local'}` : '—'}</div>
          <div><span className="text-slate-500">Operator provider: </span>{diag.operator_provider ? `${diag.operator_provider.name || diag.operator_provider.selected || '—'}${diag.operator_provider.vision_model ? ` / ${diag.operator_provider.vision_model}` : ''} · ${diag.operator_provider.configured ? 'configured' : 'not configured'}${diag.operator_provider.cloud ? ' · CLOUD — screenshots sent to provider' : ' · local'}` : '—'}</div>
          <div><span className="text-slate-500">ULTRON Brain: </span>{diag.brain ? `${diag.brain.state || '—'}${diag.brain.running_model ? ` · ${diag.brain.running_model}` : ''}${diag.brain.engine?.tag ? ` · engine ${diag.brain.engine.tag}` : ''}${diag.brain.engine?.preference ? ` · choice ${String(diag.brain.engine.preference).toUpperCase()}` : ''}${diag.brain.engine?.active ? ` · running on ${String(diag.brain.engine.active).toUpperCase()}` : ''}${diag.brain.engine?.message ? ` · ${diag.brain.engine.message}` : ''}` : '—'}</div>
          <div><span className="text-slate-500">Ollama reachable: </span>{diag.ollama_reachable === true ? 'yes ✓' : diag.ollama_reachable === false ? 'no' : 'unknown'}</div>
          <div><span className="text-slate-500">Workspace: </span><span className="break-all font-mono text-[13px]">{diag.workspace_root || '—'}</span></div>
        </div>
        <pre className="mt-4 max-h-80 overflow-auto rounded-lg bg-slate-950/70 p-3 font-mono text-xs text-slate-300">{JSON.stringify(sanitizeDiag(diag), null, 2)}</pre>
      </>}
    </div></>}
  </div>
}
