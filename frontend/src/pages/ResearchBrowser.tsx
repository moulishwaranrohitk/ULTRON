import { useState } from 'react'
import { Globe, Search, ExternalLink } from 'lucide-react'
import { api, errMsg } from '../api'
import type { ResearchResult } from '../types'
import { PageHead, ErrorBox, ModeBadge } from '../components/ui'

export function Research() {
  const [query, setQuery] = useState(''); const [url, setUrl] = useState('')
  const [result, setResult] = useState<ResearchResult | null>(null)
  const [busy, setBusy] = useState(false); const [error, setError] = useState('')
  const run = async () => {
    if (!query.trim() && !url.trim()) return
    setBusy(true); setError(''); setResult(null)
    try { setResult(await api.research(query.trim() || undefined, url.trim() || undefined)) }
    catch (e) { setError(errMsg(e)) } finally { setBusy(false) }
  }
  return <div>
    <PageHead title="Research" sub="Ask a question or give a URL — ULTRON fetches sources and summarises them."/>
    <div className="glass grid gap-3 p-5 md:grid-cols-[1.4fr_1fr_auto] md:items-end">
      <div><label className="label">Question / topic</label><input className="input" placeholder="e.g. How does Tauri compare to Electron?" value={query} onChange={e => setQuery(e.target.value)} onKeyDown={e => e.key === 'Enter' && run()}/></div>
      <div><label className="label">…or a specific URL</label><input className="input" placeholder="https://example.com/article" value={url} onChange={e => setUrl(e.target.value)} onKeyDown={e => e.key === 'Enter' && run()}/></div>
      <button className="btn-primary" disabled={busy || (!query.trim() && !url.trim())} onClick={run}><Search className="h-4 w-4"/>{busy ? 'Researching…' : 'Research'}</button>
    </div>
    {error && <div className="mt-4"><ErrorBox msg={error}/></div>}
    {result && <div className="glass mt-5 p-5">
      <div className="flex flex-wrap items-center gap-2"><h2 className="font-semibold text-white">{result.title || 'Result'}</h2><ModeBadge mode={result.mode}/></div>
      {result.error && <div className="mt-3"><ErrorBox msg={result.error}/></div>}
      {result.summary && <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-slate-100">{result.summary}</p>}
      {!!result.sources?.length && <div className="mt-4 border-t border-slate-700/50 pt-4">
        <h3 className="mb-2 text-sm font-semibold text-slate-300">Sources</h3>
        <ul className="space-y-3">{result.sources.map((s, i) => <li key={i}>
          <a className="inline-flex items-center gap-1 font-medium text-cyan-300 hover:underline" href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}<ExternalLink className="h-3.5 w-3.5"/></a>
          <div className="break-all text-xs text-slate-500">{s.url}</div>
          {s.snippet && <p className="mt-0.5 text-sm text-slate-400">{s.snippet}</p>}
        </li>)}</ul></div>}
      {!result.summary && !result.error && <p className="mt-3 text-sm text-slate-500">Backend returned no summary.</p>}
    </div>}
  </div>
}

export function BrowserPage() {
  const [url, setUrl] = useState(''); const [result, setResult] = useState<{url:string;title?:string;text?:string} | null>(null)
  const [busy, setBusy] = useState(false); const [error, setError] = useState('')
  const run = async () => {
    if (!url.trim()) return
    setBusy(true); setError(''); setResult(null)
    try { setResult(await api.browserFetch(url.trim())) } catch (e) { setError(errMsg(e)) } finally { setBusy(false) }
  }
  return <div>
    <PageHead title="Browser" sub="Fetch a page and read its extracted text."/>
    <div className="glass p-5">
      <div className="flex gap-2">
        <input className="input" placeholder="https://example.com" value={url} onChange={e => setUrl(e.target.value)} onKeyDown={e => e.key === 'Enter' && run()}/>
        <button className="btn-primary shrink-0" disabled={busy || !url.trim()} onClick={run}><Globe className="h-4 w-4"/>{busy ? 'Fetching…' : 'Fetch page'}</button>
      </div>
      <p className="mt-3 text-xs text-slate-500">Honest limit: this fetches and extracts text only. ULTRON cannot yet click, log in, or fill forms on websites — that browser automation is not built yet.</p>
    </div>
    {error && <div className="mt-4"><ErrorBox msg={error}/></div>}
    {result && <div className="glass mt-5 p-5">
      <h2 className="font-semibold text-white">{result.title || '(no title)'}</h2>
      <a className="break-all text-xs text-cyan-300 hover:underline" href={result.url} target="_blank" rel="noreferrer">{result.url}</a>
      <pre className="mt-4 max-h-[55vh] overflow-auto whitespace-pre-wrap rounded-xl bg-slate-950/60 p-4 text-sm leading-relaxed text-slate-200">{result.text || '(no text extracted)'}</pre>
    </div>}
  </div>
}
